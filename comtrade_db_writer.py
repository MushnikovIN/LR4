"""
Comtrade Database Writer Module

This module provides a class for writing COMTRADE data to a SQLite database.
"""

import sqlite3
from typing import Dict, List, Any, Optional
from pathlib import Path


class ComtradeDatabaseWriter:
    """
    A class for writing COMTRADE data to a SQLite database.
    
    This class creates database tables with appropriate column names that include
    units of measurement, and stores both raw and scaled values.
    """
    
    def __init__(self, db_path: str):
        """
        Initialize the ComtradeDatabaseWriter with a database path.
        
        Args:
            db_path: Path to the SQLite database file
        """
        self.db_path = Path(db_path)
        self.conn: Optional[sqlite3.Connection] = None
    
    def connect(self) -> sqlite3.Connection:
        """
        Establish connection to the database.
        
        Returns:
            SQLite connection object
        """
        if self.conn is None:
            self.conn = sqlite3.connect(str(self.db_path))
        return self.conn
    
    def close(self):
        """Close the database connection."""
        if self.conn:
            self.conn.close()
            self.conn = None
    
    def _sanitize_column_name(self, name: str) -> str:
        """
        Sanitize a column name to be valid for SQLite.
        
        Args:
            name: Original column name
            
        Returns:
            Sanitized column name (alphanumeric + underscores only)
        """
        # Replace any non-alphanumeric characters (except underscores) with underscores
        sanitized = ''
        for char in name:
            if char.isalnum() or char == '_':
                sanitized += char
            else:
                sanitized += '_'
        
        # Ensure the name doesn't start with a number
        if sanitized and sanitized[0].isdigit():
            sanitized = 'col_' + sanitized
        
        return sanitized
    
    def create_table_for_comtrade(self, table_name: str, cfg_data: Dict[str, Any]) -> str:
        """
        Create a database table for storing COMTRADE data based on CFG configuration.
        
        Column names include units of measurement from the CFG file.
        
        Args:
            table_name: Name of the table to create
            cfg_data: Configuration dictionary from ComtradeReader.read_cfg()
            
        Returns:
            The CREATE TABLE SQL statement
        """
        channels = cfg_data.get('channels', [])
        
        # Build column definitions
        columns = [
            'id INTEGER PRIMARY KEY AUTOINCREMENT',
            'sample_number INTEGER',
            'timestamp_us INTEGER'
        ]
        
        # Add channel columns with units in the name
        for ch in channels:
            # Create column name: "name__units" (e.g., "IphsA_W1E__kA")
            if ch.get('units'):
                col_name = f"{ch['name']}__{ch['units']}"
            else:
                col_name = ch['name']
            
            # Sanitize the column name for SQL
            safe_col_name = self._sanitize_column_name(col_name)
            
            # Determine column type based on channel type
            if ch.get('is_analog', True):
                col_type = 'REAL'
            else:
                col_type = 'INTEGER'
            
            columns.append(f'"{safe_col_name}" {col_type}')
        
        # Add status byte column if present
        if cfg_data.get('flags', '').strip():
            columns.append('status_byte INTEGER')
        
        # Create the table
        create_sql = f'CREATE TABLE IF NOT EXISTS "{table_name}" (\n    ' + ',\n    '.join(columns) + '\n)'
        
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(create_sql)
        conn.commit()
        
        return create_sql
    
    def write_comtrade_data(self, table_name: str, dat_data: Dict[str, Any], 
                           cfg_data: Dict[str, Any]) -> int:
        """
        Write COMTRADE data to the database table.
        
        Data is scaled using multiplier and offset from the CFG file.
        
        Args:
            table_name: Name of the table to write to
            dat_data: Data dictionary from ComtradeReader.read_dat()
            cfg_data: Configuration dictionary from ComtradeReader.read_cfg()
            
        Returns:
            Number of rows inserted
        """
        conn = self.connect()
        cursor = conn.cursor()
        
        channels = cfg_data.get('channels', [])
        column_names = dat_data.get('column_names', [])
        scaled_data = dat_data.get('scaled_data', [])
        sample_numbers = dat_data.get('header', {}).get('sample_numbers', [])
        timestamps = dat_data.get('header', {}).get('timestamps_us', [])
        status_bytes = dat_data.get('header', {}).get('status_bytes', None)
        
        # Build column list for INSERT
        insert_columns = ['sample_number', 'timestamp_us']
        
        for ch in channels:
            if ch.get('units'):
                col_name = f"{ch['name']}__{ch['units']}"
            else:
                col_name = ch['name']
            insert_columns.append(self._sanitize_column_name(col_name))
        
        if status_bytes:
            insert_columns.append('status_byte')
        
        # Prepare placeholders
        placeholders = ', '.join(['?' for _ in insert_columns])
        quoted_columns = ', '.join([f'"{col}"' for col in insert_columns])
        
        insert_sql = f'INSERT INTO "{table_name}" ({quoted_columns}) VALUES ({placeholders})'
        
        # Insert data in batches
        rows_inserted = 0
        batch_size = 1000
        batch = []
        
        has_status = status_bytes is not None and len(status_bytes) > 0
        
        for i in range(len(scaled_data)):
            row = [
                sample_numbers[i] if i < len(sample_numbers) else 0,
                timestamps[i] if i < len(timestamps) else 0
            ]
            
            # Add scaled channel values
            for j, value in enumerate(scaled_data[i]):
                row.append(value)
            
            # Add status byte if present
            if has_status and i < len(status_bytes):
                row.append(status_bytes[i])
            
            batch.append(row)
            
            if len(batch) >= batch_size:
                cursor.executemany(insert_sql, batch)
                rows_inserted += len(batch)
                batch = []
        
        # Insert remaining rows
        if batch:
            cursor.executemany(insert_sql, batch)
            rows_inserted += len(batch)
        
        conn.commit()
        
        return rows_inserted
    
    def write_comtrade_metadata(self, metadata_table: str, cfg_data: Dict[str, Any], 
                               dat_metadata: Dict[str, Any]) -> int:
        """
        Write COMTRADE metadata to a separate table.
        
        Args:
            metadata_table: Name of the metadata table
            cfg_data: Configuration dictionary from ComtradeReader.read_cfg()
            dat_metadata: Metadata dictionary from read_dat()['metadata']
            
        Returns:
            ID of the inserted record
        """
        conn = self.connect()
        cursor = conn.cursor()
        
        # Create metadata table if it doesn't exist
        create_sql = f'''
        CREATE TABLE IF NOT EXISTS "{metadata_table}" (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_name TEXT,
            version TEXT,
            standard_version TEXT,
            total_channels INTEGER,
            analog_channels INTEGER,
            digital_channels INTEGER,
            frequency REAL,
            sample_rate REAL,
            num_rates INTEGER,
            num_samples INTEGER,
            start_time TEXT,
            end_time TEXT,
            data_format TEXT,
            cfg_file TEXT,
            dat_file TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        '''
        cursor.execute(create_sql)
        
        # Prepare metadata values
        start_time_str = ''
        if cfg_data.get('start_time'):
            start_time_str = cfg_data['start_time'].isoformat()
        
        end_time_str = ''
        if cfg_data.get('end_time'):
            end_time_str = cfg_data['end_time'].isoformat()
        
        insert_sql = f'''
        INSERT INTO "{metadata_table}" (
            record_name, version, standard_version, total_channels,
            analog_channels, digital_channels, frequency, sample_rate,
            num_rates, num_samples, start_time, end_time, data_format,
            cfg_file, dat_file
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        '''
        
        # Extract record name from file path
        record_name = Path(dat_metadata.get('dat_file', '')).stem
        
        cursor.execute(insert_sql, (
            record_name,
            cfg_data.get('version', ''),
            cfg_data.get('standard_version', ''),
            cfg_data.get('total_channels', 0),
            cfg_data.get('analog_channels', 0),
            cfg_data.get('digital_channels', 0),
            cfg_data.get('frequency', 0),
            cfg_data.get('sample_rate', 0),
            cfg_data.get('num_rates', 0),
            cfg_data.get('num_samples', 0),
            start_time_str,
            end_time_str,
            cfg_data.get('data_format', ''),
            dat_metadata.get('cfg_file', ''),
            dat_metadata.get('dat_file', '')
        ))
        
        conn.commit()
        
        return cursor.lastrowid
    
    def get_table_info(self, table_name: str) -> List[Dict[str, Any]]:
        """
        Get information about columns in a table.
        
        Args:
            table_name: Name of the table
            
        Returns:
            List of dictionaries with column information
        """
        conn = self.connect()
        cursor = conn.cursor()
        
        cursor.execute(f'PRAGMA table_info("{table_name}")')
        columns = cursor.fetchall()
        
        result = []
        for col in columns:
            result.append({
                'cid': col[0],
                'name': col[1],
                'type': col[2],
                'notnull': col[3],
                'default_value': col[4],
                'pk': col[5]
            })
        
        return result
    
    def drop_table(self, table_name: str):
        """
        Drop a table from the database.
        
        Args:
            table_name: Name of the table to drop
        """
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(f'DROP TABLE IF EXISTS "{table_name}"')
        conn.commit()
