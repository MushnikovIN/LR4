"""
Comtrade Reader and Database Writer Module

This module provides classes for reading COMTRADE oscillogram files (.cfg and .dat)
and writing the processed data to a SQLite database.

COMTRADE format specification: https://sank6.ru/docs_comtrade_viewer/comtrade.html
"""

import re
import sqlite3
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path


class ComtradeReader:
    """
    A class for reading COMTRADE oscillogram files.
    
    This class can parse both .cfg (configuration) and .dat (data) files
    and return dictionaries with the extracted information.
    """
    
    def __init__(self, cfg_path: str, dat_path: Optional[str] = None):
        """
        Initialize the ComtradeReader with paths to configuration and data files.
        
        Args:
            cfg_path: Path to the .cfg configuration file
            dat_path: Path to the .dat data file (optional, can be derived from cfg_path)
        """
        self.cfg_path = Path(cfg_path)
        if dat_path is None:
            # Derive dat_path from cfg_path by changing extension
            self.dat_path = self.cfg_path.with_suffix('.dat')
        else:
            self.dat_path = Path(dat_path)
        
        self._cfg_data: Optional[Dict[str, Any]] = None
        self._dat_data: Optional[Dict[str, Any]] = None
    
    def read_cfg(self) -> Dict[str, Any]:
        """
        Read and parse the .cfg configuration file.
        
        Returns:
            Dictionary containing:
            - version: COMTRADE version string
            - total_channels: Total number of channels
            - analog_channels: Number of analog channels
            - digital_channels: Number of digital channels
            - channels: List of channel definitions with properties
            - sample_rate: Sampling rate in Hz
            - frequency: Power system frequency in Hz
            - num_samples: Number of samples in the file
            - start_time: Start timestamp of the recording
            - end_time: End timestamp of the recording
            - data_format: Data format type (ASCII, BINARY, etc.)
            - raw_content: Raw lines from the CFG file
        """
        with open(self.cfg_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        cfg_data = {
            'raw_content': [line.rstrip('\n\r') for line in lines],
            'channels': []
        }
        
        # Line 1: Version info (e.g., "EMTDC_Simulation , 1,1999")
        version_line = lines[0].strip()
        parts = [p.strip() for p in version_line.split(',')]
        cfg_data['version'] = parts[0] if parts else ''
        if len(parts) >= 3:
            cfg_data['standard_version'] = parts[2]
        
        # Line 2: Channel counts (e.g., " 7, 6A, 1D")
        channel_line = lines[1].strip()
        channel_parts = [p.strip() for p in channel_line.split(',')]
        cfg_data['total_channels'] = int(channel_parts[0])
        
        # Parse analog and digital channel counts
        analog_count = 0
        digital_count = 0
        for part in channel_parts[1:]:
            match = re.match(r'(\d+)([AD])', part)
            if match:
                count = int(match.group(1))
                channel_type = match.group(2)
                if channel_type == 'A':
                    analog_count = count
                elif channel_type == 'D':
                    digital_count = count
        
        cfg_data['analog_channels'] = analog_count
        cfg_data['digital_channels'] = digital_count
        
        # Lines 3 to N+2: Channel definitions
        # Format: index, name, phasing_id, CCITT, units, multiplier, offset, min, max, norm, line_num, data_type, status
        channel_start = 2
        for i in range(cfg_data['total_channels']):
            line_idx = channel_start + i
            if line_idx < len(lines):
                channel_info = self._parse_channel_line(lines[line_idx].strip())
                cfg_data['channels'].append(channel_info)
        
        # Line after channels: Sample rate (e.g., "50" or "4000")
        sample_rate_idx = channel_start + cfg_data['total_channels']
        if sample_rate_idx < len(lines):
            cfg_data['sample_rate'] = float(lines[sample_rate_idx].strip())
        
        # Next line: Frequency (e.g., "1" or "50")
        freq_idx = sample_rate_idx + 1
        if freq_idx < len(lines):
            cfg_data['frequency'] = float(lines[freq_idx].strip())
        
        # Next line: Number of samples (e.g., " 4000,      8000")
        samples_idx = freq_idx + 1
        if samples_idx < len(lines):
            sample_parts = [p.strip() for p in lines[samples_idx].strip().split(',')]
            cfg_data['num_samples'] = int(sample_parts[0])
            if len(sample_parts) > 1:
                cfg_data['first_sample_number'] = int(sample_parts[1])
        
        # Next line: Start date/time (e.g., "14/03/2022,15:13:20.000000    ")
        start_time_idx = samples_idx + 1
        if start_time_idx < len(lines):
            cfg_data['start_time'] = self._parse_datetime(lines[start_time_idx].strip())
            cfg_data['start_time_raw'] = lines[start_time_idx].strip()
        
        # Next line: End date/time
        end_time_idx = start_time_idx + 1
        if end_time_idx < len(lines):
            cfg_data['end_time'] = self._parse_datetime(lines[end_time_idx].strip())
            cfg_data['end_time_raw'] = lines[end_time_idx].strip()
        
        # Next line: Data format (e.g., "ASCII")
        format_idx = end_time_idx + 1
        if format_idx < len(lines):
            cfg_data['data_format'] = lines[format_idx].strip().upper()
        
        # Next line: Additional flags (e.g., "1" for security byte presence)
        flags_idx = format_idx + 1
        if flags_idx < len(lines):
            cfg_data['flags'] = lines[flags_idx].strip()
        
        self._cfg_data = cfg_data
        return cfg_data
    
    def _parse_channel_line(self, line: str) -> Dict[str, Any]:
        """
        Parse a single channel definition line from the CFG file.
        
        Args:
            line: Raw channel definition line
            
        Returns:
            Dictionary with channel properties
        """
        # Split by comma, but handle the format carefully
        # Format varies between analog and digital channels
        # Analog: index, name, phasing_id, CCITT, units, multiplier, offset, min, max, norm, line_num, data_type, status
        # Digital: index, name, phasing_id, CCITT, units, multiplier, offset, min, max, norm, line_num, data_type, status
        
        parts = [p.strip() for p in line.split(',')]
        
        # Helper function to safely parse numeric values
        def safe_float(val, default=0.0):
            try:
                return float(val) if val else default
            except (ValueError, TypeError):
                return default
        
        def safe_int(val, default=0):
            try:
                return int(float(val)) if val else default
            except (ValueError, TypeError):
                return default
        
        # Determine channel type based on number of parts and content
        # Analog channels typically have 13 parts, digital may have fewer
        is_digital = len(parts) < 10 or (len(parts) >= 5 and not any(c.isdigit() for c in parts[4] if parts[4]))
        
        channel = {
            'index': safe_int(parts[0], 0) if len(parts) > 0 else 0,
            'name': parts[1] if len(parts) > 1 else '',
            'phasing_id': parts[2] if len(parts) > 2 else '',
            'ccitt': parts[3] if len(parts) > 3 else '',
            'units': parts[4] if len(parts) > 4 else '',
            'multiplier': safe_float(parts[5], 1.0) if len(parts) > 5 else 1.0,
            'offset': safe_float(parts[6], 0.0) if len(parts) > 6 else 0.0,
            'min_val': safe_float(parts[7], 0.0) if len(parts) > 7 else 0.0,
            'max_val': safe_float(parts[8], 0.0) if len(parts) > 8 else 0.0,
            'norm': safe_float(parts[9], 1.0) if len(parts) > 9 else 1.0,
            'line_num': safe_int(parts[10], 1) if len(parts) > 10 else 1,
            'data_type': parts[11] if len(parts) > 11 else ('D' if is_digital else 'S'),
            'status': parts[12] if len(parts) > 12 else ''
        }
        
        # Determine if channel is analog or digital based on data_type or name
        channel['is_analog'] = channel['data_type'].upper() in ['S', 'I', 'F'] or (
            'A' in channel.get('phasing_id', '') and channel['data_type'].upper() != 'D'
        )
        
        return channel
    
    def _parse_datetime(self, dt_string: str) -> Optional[datetime]:
        """
        Parse a datetime string from COMTRADE format.
        
        Args:
            dt_string: Date/time string in format "DD/MM/YYYY,HH:MM:SS.ffffff"
            
        Returns:
            datetime object or None if parsing fails
        """
        try:
            # Handle format: "14/03/2022,15:13:20.000000"
            dt_string = dt_string.strip()
            if ',' in dt_string:
                date_part, time_part = dt_string.split(',', 1)
                # Parse date
                day, month, year = map(int, date_part.split('/'))
                # Parse time (may include microseconds)
                time_components = time_part.split(':')
                hour = int(time_components[0])
                minute = int(time_components[1])
                
                # Handle seconds with optional microseconds
                sec_parts = time_components[2].split('.')
                second = int(sec_parts[0])
                microsecond = int(sec_parts[1].ljust(6, '0')[:6]) if len(sec_parts) > 1 else 0
                
                return datetime(year, month, day, hour, minute, second, microsecond)
        except (ValueError, IndexError):
            pass
        return None
    
    def read_dat(self) -> Dict[str, Any]:
        """
        Read and parse the .dat data file.
        
        Returns:
            Dictionary containing:
            - header: Information about each row (sample number, timestamp, status)
            - data: 2D array of raw values (samples x channels)
            - scaled_data: 2D array of scaled values using multiplier and offset
            - column_names: List of column names with units
            - timestamps: Array of timestamps for each sample
            - metadata: Reference to CFG data used for scaling
        """
        if self._cfg_data is None:
            self.read_cfg()
        
        cfg_data = self._cfg_data
        channels = cfg_data['channels']
        num_channels = len(channels)
        
        # Initialize data structures
        raw_data = []
        scaled_data = []
        sample_numbers = []
        timestamps = []
        status_bytes = []
        
        # Column names with units
        column_names = []
        for ch in channels:
            # Create column name: "name (units)" or just "name" if no units
            if ch['units']:
                col_name = f"{ch['name']} ({ch['units']})"
            else:
                col_name = ch['name']
            column_names.append(col_name)
        
        # Add header columns
        header_columns = ['sample_number', 'timestamp_us']
        if cfg_data.get('data_format') == 'ASCII' and cfg_data.get('flags', '').strip():
            header_columns.append('status_byte')
        
        with open(self.dat_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                
                # Parse CSV values
                values = [v.strip() for v in line.split(',')]
                
                if len(values) < 2:
                    continue
                
                # First value: sample number
                sample_num = int(values[0])
                sample_numbers.append(sample_num)
                
                # Second value: timestamp in microseconds
                timestamp_us = int(values[1])
                timestamps.append(timestamp_us)
                
                # Determine where channel data starts
                # Check if there's a status byte at the end
                has_status = False
                if cfg_data.get('flags', '').strip():
                    # Status byte is typically the last value
                    if len(values) > num_channels + 2:
                        has_status = True
                        status_bytes.append(int(values[-1]))
                
                # Extract channel values
                channel_values_start = 2
                channel_values_end = len(values) - 1 if has_status else len(values)
                
                raw_row = []
                scaled_row = []
                
                for i in range(min(num_channels, channel_values_end - channel_values_start)):
                    try:
                        raw_value = float(values[channel_values_start + i])
                        raw_row.append(raw_value)
                        
                        # Apply scaling: scaled_value = raw_value * multiplier + offset
                        multiplier = channels[i]['multiplier']
                        offset = channels[i]['offset']
                        scaled_value = raw_value * multiplier + offset
                        scaled_row.append(scaled_value)
                    except (ValueError, IndexError):
                        raw_row.append(0.0)
                        scaled_row.append(0.0)
                
                raw_data.append(raw_row)
                scaled_data.append(scaled_row)
        
        dat_data = {
            'header': {
                'columns': header_columns + column_names,
                'sample_numbers': sample_numbers,
                'timestamps_us': timestamps,
                'status_bytes': status_bytes if status_bytes else None
            },
            'data': raw_data,
            'scaled_data': scaled_data,
            'column_names': column_names,
            'channel_info': channels,
            'metadata': {
                'cfg_file': str(self.cfg_path),
                'dat_file': str(self.dat_path),
                'num_samples': len(raw_data),
                'num_channels': num_channels,
                'sample_rate': cfg_data.get('sample_rate', 0),
                'start_time': cfg_data.get('start_time'),
                'data_format': cfg_data.get('data_format', 'ASCII')
            }
        }
        
        self._dat_data = dat_data
        return dat_data
    
    def get_scaled_dataframe_data(self) -> Tuple[List[str], List[List[float]], List[int]]:
        """
        Get data ready for DataFrame creation with scaled values.
        
        Returns:
            Tuple of (column_names, scaled_data, timestamps)
        """
        if self._dat_data is None:
            self.read_dat()
        
        dat_data = self._dat_data
        columns = ['sample_number', 'timestamp_us'] + dat_data['column_names']
        
        # Combine sample numbers, timestamps, and scaled data
        combined_data = []
        for i, row in enumerate(dat_data['scaled_data']):
            combined_row = [
                dat_data['header']['sample_numbers'][i],
                dat_data['header']['timestamps_us'][i]
            ] + row
            combined_data.append(combined_row)
        
        return columns, combined_data, dat_data['header']['timestamps_us']


class ComtradeDatabaseWriter:
    """
    A class for writing COMTRADE data to a SQLite database.
    
    This class creates database tables with appropriate column names that include
    units of measurement, and stores both raw and scaled values.
    """
    
    def __init__(self, db_path: str):
        """
        Initialize the database writer.
        
        Args:
            db_path: Path to the SQLite database file
        """
        self.db_path = Path(db_path)
        self.conn: Optional[sqlite3.Connection] = None
    
    def connect(self):
        """Establish connection to the database."""
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
    
    def close(self):
        """Close the database connection."""
        if self.conn:
            self.conn.close()
            self.conn = None
    
    def __enter__(self):
        """Context manager entry."""
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.close()
    
    def create_table_for_comtrade(self, table_name: str, reader: ComtradeReader,
                                   store_raw: bool = True) -> str:
        """
        Create a database table for storing COMTRADE data.
        
        Column names include units of measurement from the CFG file.
        
        Args:
            table_name: Name of the table to create
            reader: ComtradeReader instance with loaded data
            store_raw: Whether to store raw (unscaled) values in separate columns
            
        Returns:
            The CREATE TABLE SQL statement
        """
        if reader._cfg_data is None:
            reader.read_cfg()
        if reader._dat_data is None:
            reader.read_dat()
        
        cfg_data = reader._cfg_data
        channels = cfg_data['channels']
        
        # Build column definitions
        columns = []
        
        # Standard columns
        columns.append("id INTEGER PRIMARY KEY AUTOINCREMENT")
        columns.append("sample_number INTEGER NOT NULL")
        columns.append("timestamp_us INTEGER NOT NULL")
        columns.append("timestamp_seconds REAL")
        
        # Add status byte column if present
        if cfg_data.get('flags', '').strip():
            columns.append("status_byte INTEGER")
        
        # Add channel columns with units in column names
        for ch in channels:
            # Create safe column name from channel name
            base_name = ch['name'].replace(':', '_').replace(' ', '_').replace('-', '_')
            units = ch['units'] if ch['units'] else 'unitless'
            units_clean = units.replace('/', '_per_').replace('^', '_pow_').replace(' ', '_')
            
            # Column name format: channel_name_units
            col_name = f"{base_name}_{units_clean}"
            
            # Scaled value column (primary)
            columns.append(f'"{col_name}" REAL')
            
            # Optionally store raw value
            if store_raw:
                columns.append(f'"{col_name}_raw" REAL')
            
            # Store multiplier and offset as metadata (could be in separate table)
        
        # Metadata columns
        columns.append("cfg_file TEXT")
        columns.append("dat_file TEXT")
        columns.append("created_at TEXT DEFAULT CURRENT_TIMESTAMP")
        
        # Create table SQL
        create_sql = f'CREATE TABLE IF NOT EXISTS "{table_name}" (\n    ' + ',\n    '.join(columns) + '\n)'
        
        if self.conn:
            cursor = self.conn.cursor()
            cursor.execute(create_sql)
            self.conn.commit()
        
        return create_sql
    
    def write_comtrade_data(self, table_name: str, reader: ComtradeReader,
                            batch_size: int = 1000) -> int:
        """
        Write COMTRADE data to the database.
        
        Args:
            table_name: Name of the table to write to
            reader: ComtradeReader instance with loaded data
            batch_size: Number of rows to insert in each batch
            
        Returns:
            Number of rows inserted
        """
        if reader._cfg_data is None:
            reader.read_cfg()
        if reader._dat_data is None:
            reader.read_dat()
        
        if not self.conn:
            self.connect()
        
        cfg_data = reader._cfg_data
        dat_data = reader._dat_data
        channels = cfg_data['channels']
        
        # Get column names matching the table structure
        cursor = self.conn.cursor()
        cursor.execute(f'PRAGMA table_info("{table_name}")')
        table_columns = {row[1]: row[0] for row in cursor.fetchall()}
        
        # Prepare insert statement
        placeholders = []
        column_order = []
        
        # Standard columns
        if 'sample_number' in table_columns:
            column_order.append('sample_number')
            placeholders.append('?')
        if 'timestamp_us' in table_columns:
            column_order.append('timestamp_us')
            placeholders.append('?')
        if 'timestamp_seconds' in table_columns:
            column_order.append('timestamp_seconds')
            placeholders.append('?')
        if 'status_byte' in table_columns:
            column_order.append('status_byte')
            placeholders.append('?')
        
        # Channel columns
        channel_col_names = []
        for ch in channels:
            base_name = ch['name'].replace(':', '_').replace(' ', '_').replace('-', '_')
            units = ch['units'] if ch['units'] else 'unitless'
            units_clean = units.replace('/', '_per_').replace('^', '_pow_').replace(' ', '_')
            col_name = f"{base_name}_{units_clean}"
            channel_col_names.append((col_name, ch))
        
        for col_name, ch in channel_col_names:
            if col_name in table_columns:
                column_order.append(col_name)
                placeholders.append('?')
            if f"{col_name}_raw" in table_columns:
                column_order.append(f"{col_name}_raw")
                placeholders.append('?')
        
        # Metadata columns
        if 'cfg_file' in table_columns:
            column_order.append('cfg_file')
            placeholders.append('?')
        if 'dat_file' in table_columns:
            column_order.append('dat_file')
            placeholders.append('?')
        
        insert_sql = f'INSERT INTO "{table_name}" ({", ".join(column_order)}) VALUES ({", ".join(placeholders)})'
        
        # Prepare data for insertion
        rows_to_insert = []
        num_samples = len(dat_data['scaled_data'])
        has_status = dat_data['header'].get('status_bytes') is not None
        
        for i in range(num_samples):
            row = []
            
            # Standard values
            if 'sample_number' in column_order:
                row.append(dat_data['header']['sample_numbers'][i])
            if 'timestamp_us' in column_order:
                row.append(dat_data['header']['timestamps_us'][i])
            if 'timestamp_seconds' in column_order:
                row.append(dat_data['header']['timestamps_us'][i] / 1_000_000.0)
            if 'status_byte' in column_order:
                if has_status and i < len(dat_data['header']['status_bytes']):
                    row.append(dat_data['header']['status_bytes'][i])
                else:
                    row.append(None)
            
            # Channel values (scaled and raw)
            for col_name, ch in channel_col_names:
                if col_name in column_order:
                    if i < len(dat_data['scaled_data']) and len(dat_data['scaled_data'][i]) > channels.index(ch):
                        row.append(dat_data['scaled_data'][i][channels.index(ch)])
                    else:
                        row.append(None)
                if f"{col_name}_raw" in column_order:
                    if i < len(dat_data['data']) and len(dat_data['data'][i]) > channels.index(ch):
                        row.append(dat_data['data'][i][channels.index(ch)])
                    else:
                        row.append(None)
            
            # Metadata
            if 'cfg_file' in column_order:
                row.append(str(reader.cfg_path))
            if 'dat_file' in column_order:
                row.append(str(reader.dat_path))
            
            rows_to_insert.append(row)
            
            # Batch insert
            if len(rows_to_insert) >= batch_size:
                cursor.executemany(insert_sql, rows_to_insert)
                rows_to_insert = []
        
        # Insert remaining rows
        if rows_to_insert:
            cursor.executemany(insert_sql, rows_to_insert)
        
        self.conn.commit()
        
        return num_samples
    
    def write_comtrade_metadata(self, table_name: str, reader: ComtradeReader):
        """
        Write COMTRADE metadata to a separate metadata table.
        
        Args:
            table_name: Base name for the metadata table (will append _metadata)
            reader: ComtradeReader instance with loaded data
        """
        if reader._cfg_data is None:
            reader.read_cfg()
        
        if not self.conn:
            self.connect()
        
        cfg_data = reader._cfg_data
        metadata_table = f"{table_name}_metadata"
        
        # Create metadata table
        create_sql = f'''
        CREATE TABLE IF NOT EXISTS "{metadata_table}" (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT NOT NULL,
            value TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        '''
        
        cursor = self.conn.cursor()
        cursor.execute(create_sql)
        
        # Insert metadata
        metadata_items = [
            ('version', cfg_data.get('version', '')),
            ('standard_version', cfg_data.get('standard_version', '')),
            ('total_channels', str(cfg_data.get('total_channels', 0))),
            ('analog_channels', str(cfg_data.get('analog_channels', 0))),
            ('digital_channels', str(cfg_data.get('digital_channels', 0))),
            ('sample_rate', str(cfg_data.get('sample_rate', 0))),
            ('frequency', str(cfg_data.get('frequency', 0))),
            ('num_samples', str(cfg_data.get('num_samples', 0))),
            ('start_time', str(cfg_data.get('start_time', ''))),
            ('end_time', str(cfg_data.get('end_time', ''))),
            ('data_format', cfg_data.get('data_format', '')),
            ('cfg_file', str(reader.cfg_path)),
            ('dat_file', str(reader.dat_path))
        ]
        
        insert_sql = f'INSERT INTO "{metadata_table}" (key, value) VALUES (?, ?)'
        cursor.executemany(insert_sql, metadata_items)
        
        # Insert channel metadata
        for ch in cfg_data.get('channels', []):
            channel_meta = [
                (f"channel_{ch['index']}_name", ch['name']),
                (f"channel_{ch['index']}_units", ch['units']),
                (f"channel_{ch['index']}_multiplier", str(ch['multiplier'])),
                (f"channel_{ch['index']}_offset", str(ch['offset'])),
                (f"channel_{ch['index']}_min_val", str(ch['min_val'])),
                (f"channel_{ch['index']}_max_val", str(ch['max_val'])),
                (f"channel_{ch['index']}_data_type", ch['data_type'])
            ]
            cursor.executemany(insert_sql, channel_meta)
        
        self.conn.commit()
    
    def get_table_info(self, table_name: str) -> List[Dict[str, Any]]:
        """
        Get information about columns in a table.
        
        Args:
            table_name: Name of the table
            
        Returns:
            List of dictionaries with column information
        """
        if not self.conn:
            self.connect()
        
        cursor = self.conn.cursor()
        cursor.execute(f'PRAGMA table_info("{table_name}")')
        
        columns = []
        for row in cursor.fetchall():
            columns.append({
                'cid': row[0],
                'name': row[1],
                'type': row[2],
                'notnull': row[3],
                'default_value': row[4],
                'pk': row[5]
            })
        
        return columns
    
    def query_data(self, table_name: str, limit: int = 100) -> List[Dict[str, Any]]:
        """
        Query data from a table.
        
        Args:
            table_name: Name of the table
            limit: Maximum number of rows to return
            
        Returns:
            List of dictionaries with row data
        """
        if not self.conn:
            self.connect()
        
        cursor = self.conn.cursor()
        cursor.execute(f'SELECT * FROM "{table_name}" LIMIT ?', (limit,))
        
        rows = []
        for row in cursor.fetchall():
            row_dict = dict(zip([d[0] for d in cursor.description], row))
            rows.append(row_dict)
        
        return rows


def main():
    """Example usage of ComtradeReader and ComtradeDatabaseWriter."""
    import os
    
    # Example file paths
    cfg_file = "oscillograms_9/TestSignals1.cfg"
    dat_file = "oscillograms_9/TestSignals1.dat"
    db_file = "comtrade_data.db"
    
    # Check if files exist
    if not os.path.exists(cfg_file):
        print(f"CFG file not found: {cfg_file}")
        return
    
    if not os.path.exists(dat_file):
        print(f"DAT file not found: {dat_file}")
        return
    
    # Create reader and load data
    print("Reading COMTRADE files...")
    reader = ComtradeReader(cfg_file, dat_file)
    
    # Read CFG file
    cfg_data = reader.read_cfg()
    print(f"\n=== CFG Data ===")
    print(f"Version: {cfg_data.get('version', 'N/A')}")
    print(f"Total channels: {cfg_data.get('total_channels', 0)}")
    print(f"Analog channels: {cfg_data.get('analog_channels', 0)}")
    print(f"Digital channels: {cfg_data.get('digital_channels', 0)}")
    print(f"Sample rate: {cfg_data.get('sample_rate', 0)} Hz")
    print(f"Frequency: {cfg_data.get('frequency', 0)} Hz")
    print(f"Number of samples: {cfg_data.get('num_samples', 0)}")
    print(f"Start time: {cfg_data.get('start_time', 'N/A')}")
    print(f"Data format: {cfg_data.get('data_format', 'N/A')}")
    
    print(f"\n=== Channels ===")
    for ch in cfg_data.get('channels', []):
        print(f"  {ch['index']}: {ch['name']} [{ch['units']}] - "
              f"multiplier={ch['multiplier']}, offset={ch['offset']}")
    
    # Read DAT file
    dat_data = reader.read_dat()
    print(f"\n=== DAT Data ===")
    print(f"Samples loaded: {len(dat_data['scaled_data'])}")
    print(f"Columns: {dat_data['column_names']}")
    
    if dat_data['scaled_data']:
        print(f"\nFirst sample (scaled values):")
        for i, val in enumerate(dat_data['scaled_data'][0]):
            print(f"  {dat_data['column_names'][i]}: {val:.6f}")
    
    # Write to database
    print(f"\n=== Writing to Database ===")
    table_name = "test_signals_1"
    
    with ComtradeDatabaseWriter(db_file) as db_writer:
        # Create table
        create_sql = db_writer.create_table_for_comtrade(table_name, reader, store_raw=True)
        print(f"Table created:\n{create_sql}")
        
        # Write data
        num_rows = db_writer.write_comtrade_data(table_name, reader)
        print(f"\nInserted {num_rows} rows into '{table_name}'")
        
        # Write metadata
        db_writer.write_comtrade_metadata(table_name, reader)
        print(f"Metadata written to '{table_name}_metadata'")
        
        # Verify data
        print(f"\n=== Verification ===")
        table_info = db_writer.get_table_info(table_name)
        print(f"Table columns:")
        for col in table_info:
            print(f"  {col['name']} ({col['type']})")
        
        # Query sample data
        sample_data = db_writer.query_data(table_name, limit=5)
        print(f"\nFirst 5 rows:")
        for row in sample_data:
            print(f"  Sample {row['sample_number']}: ts={row['timestamp_us']} μs")
    
    print(f"\nDatabase saved to: {db_file}")


if __name__ == "__main__":
    main()
