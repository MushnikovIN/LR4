"""
Comtrade Reader Module

This module provides a class for reading COMTRADE oscillogram files (.cfg and .dat).

COMTRADE format specification: https://sank6.ru/docs_comtrade_viewer/comtrade.html
"""

import re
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
            - frequency: Power system frequency in Hz (e.g., 50)
            - sample_rate: Sampling rate in Hz (e.g., 4000)
            - num_rates: Number of sampling rates (nrates)
            - num_samples: Total number of samples (endsampl)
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
        
        # Line after channels: Frequency (e.g., "50" for 50 Hz power system frequency)
        freq_idx = channel_start + cfg_data['total_channels']
        if freq_idx < len(lines):
            cfg_data['frequency'] = float(lines[freq_idx].strip())
        
        # Next line: Number of sampling rates (nrates), typically 1
        nrates_idx = freq_idx + 1
        if nrates_idx < len(lines):
            cfg_data['num_rates'] = int(lines[nrates_idx].strip())
        
        # Next line: Sampling rate and last sample number (e.g., "4000, 8000")
        # Format: sssssl, endsampl
        # sssssl = sampling rate in Hz
        # endsampl = last sample number for this rate
        samples_idx = nrates_idx + 1
        if samples_idx < len(lines):
            sample_parts = [p.strip() for p in lines[samples_idx].strip().split(',')]
            cfg_data['sample_rate'] = float(sample_parts[0])
            if len(sample_parts) > 1:
                cfg_data['num_samples'] = int(sample_parts[1])
            else:
                # If only one value, it's the sample rate
                cfg_data['num_samples'] = int(sample_parts[0])
        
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
            # Create column name: "name__units" (using __ as separator for DB compatibility)
            if ch['units']:
                col_name = f"{ch['name']}__{ch['units']}"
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
                'frequency': cfg_data.get('frequency', 0),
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
