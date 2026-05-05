"""
Comtrade Reader Module
"""

import re
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple
from pathlib import Path


class ComtradeReader:
    def __init__(self, cfg_path: str, dat_path: Optional[str] = None):
        self.cfg_path = Path(cfg_path)
        if dat_path is None:
            self.dat_path = self.cfg_path.with_suffix('.dat')
        else:
            self.dat_path = Path(dat_path)
        
        self._cfg_data: Optional[Dict[str, Any]] = None
        self._dat_data: Optional[Dict[str, Any]] = None

    @property
    def read_cfg(self) -> Dict[str, Any]:
        with open(self.cfg_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
        
        cfg_data = {'channels': []}
        
        # Line 1: Version info
        version_line = lines[0].strip()
        parts = [p.strip() for p in version_line.split(',')]
        cfg_data['version'] = parts[0] if parts else ''
        if len(parts) >= 3:
            cfg_data['standard_version'] = parts[2]
        
        # Line 2: Channel counts
        channel_line = lines[1].strip()
        channel_parts = [p.strip() for p in channel_line.split(',')]
        cfg_data['total_channels'] = int(channel_parts[0])
        cfg_data['analog_channels'] = int(channel_parts[1][:-1])
        cfg_data['digital_channels'] = int(channel_parts[2][:-1])
        
        # Lines 3 to N+2: Channel definitions
        channel_start = 2
        for i in range(cfg_data['total_channels']):
            line_idx = channel_start + i
            if line_idx < len(lines):
                channel_info = self._parse_channel_line(lines[line_idx].strip())
                cfg_data['channels'].append(channel_info)
        
        # Frequency
        freq_idx = channel_start + cfg_data['total_channels']
        if freq_idx < len(lines):
            cfg_data['frequency'] = float(lines[freq_idx].strip())
        
        # Number of sampling rates
        nrates_idx = freq_idx + 1
        if nrates_idx < len(lines):
            cfg_data['num_rates'] = int(lines[nrates_idx].strip())
        
        # Sampling rate and last sample number
        samples_idx = nrates_idx + 1
        if samples_idx < len(lines):
            sample_parts = [p.strip() for p in lines[samples_idx].strip().split(',')]
            cfg_data['sample_rate'] = float(sample_parts[0])
            cfg_data['num_samples'] = int(sample_parts[1]) if len(sample_parts) > 1 else int(sample_parts[0])
        
        # Start time
        start_time_idx = samples_idx + 1
        if start_time_idx < len(lines):
            cfg_data['start_time'] = self._parse_datetime(lines[start_time_idx].strip())
        
        # End time
        end_time_idx = start_time_idx + 1
        if end_time_idx < len(lines):
            cfg_data['end_time'] = self._parse_datetime(lines[end_time_idx].strip())
        
        # Data format
        format_idx = end_time_idx + 1
        if format_idx < len(lines):
            cfg_data['data_format'] = lines[format_idx].strip().upper()
        
        # Flags
        flags_idx = format_idx + 1
        if flags_idx < len(lines):
            cfg_data['flags'] = lines[flags_idx].strip()
        
        self._cfg_data = cfg_data
        return cfg_data
    
    def _parse_channel_line(self, line: str) -> Dict[str, Any]:
        parts = [p.strip() for p in line.split(',')]

        # Определяем тип канала по количеству полей
        # Дискретный канал: nn,id,m (3 поля) где m - нормальное состояние (0 или 1)
        # Аналоговый канал: 13 полей
        #   index,name,phasing_id,ccitt,units,multiplier,offset,skew,min_val,max_val,primary,secondary,PS
        is_digital = len(parts) < 10

        if is_digital:
            # Дискретный канал: nn,id,m
            # где m - нормальное состояние этого канала (0 или 1)
            channel = {
                'index': int(float(parts[0])) if len(parts) > 0 and parts[0] else 0,
                'name': parts[1] if len(parts) > 1 else '',
                'normal_state': int(float(parts[2])) if len(parts) > 2 and parts[2] else 0
            }
        else:
            # Аналоговый канал со всеми полями
            channel = {
                'index': int(float(parts[0])) if len(parts) > 0 and parts[0] else 0,
                'name': parts[1] if len(parts) > 1 else '',
                'phasing_id': parts[2] if len(parts) > 2 else '',
                'ccitt': parts[3] if len(parts) > 3 else '',
                'units': parts[4] if len(parts) > 4 else '',
                'multiplier': float(parts[5]) if len(parts) > 5 and parts[5] else 1.0,
                'offset': float(parts[6]) if len(parts) > 6 and parts[6] else 0.0,
                'skew': float(parts[7]) if len(parts) > 7 and parts[7] else 0.0,
                'min_val': float(parts[8]) if len(parts) > 8 and parts[8] else 0.0,
                'max_val': float(parts[9]) if len(parts) > 9 and parts[9] else 0.0,
                'primary': float(parts[10]) if len(parts) > 10 and parts[10] else 1.0,
                'secondary': float(parts[11]) if len(parts) > 11 and parts[11] else 1.0,
                'ps_indicator': parts[12] if len(parts) > 12 else 'S'
            }
        
        return channel
    
    def _parse_datetime(self, dt_string: str) -> Optional[datetime]:
        try:
            dt_string = dt_string.strip()
            if ',' in dt_string:
                date_part, time_part = dt_string.split(',', 1)
                day, month, year = map(int, date_part.split('/'))
                time_components = time_part.split(':')
                hour = int(time_components[0])
                minute = int(time_components[1])
                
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
            Dictionary containing only processed data for database insertion:
            - scaled_data: 2D array of scaled values (samples x channels)
            - column_names: List of column names with units
            - sample_numbers: Array of sample numbers
            - timestamps_us: Array of timestamps in microseconds
            - status_bytes: Array of status bytes (if present, else None)
        """
        if self._cfg_data is None:
            self.read_cfg
        
        cfg_data = self._cfg_data
        channels = cfg_data['channels']
        num_channels = len(channels)
        
        # Initialize data structures
        scaled_data = []
        sample_numbers = []
        timestamps_us = []
        status_bytes = []
        
        # Column names with units
        column_names = []
        for ch in channels:
            if ch.get('units'):
                col_name = f"{ch['name']}__{ch['units']}"
            else:
                col_name = ch['name']
            column_names.append(col_name)
        
        has_status = cfg_data.get('data_format') == 'ASCII' and cfg_data.get('flags', '').strip()
        
        with open(self.dat_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                
                values = [v.strip() for v in line.split(',')]
                
                if len(values) < 2:
                    continue
                
                # Sample number and timestamp
                sample_numbers.append(int(values[0]))
                timestamps_us.append(int(values[1]))
                
                # Check for status byte
                current_status = None
                if has_status and len(values) > num_channels + 2:
                    current_status = int(values[-1])
                    status_bytes.append(current_status)
                
                # Extract and scale channel values
                channel_start = 2
                channel_end = len(values) - 1 if current_status is not None else len(values)
                
                scaled_row = []
                for i in range(min(num_channels, channel_end - channel_start)):
                    try:
                        raw_value = float(values[channel_start + i])
                        ch = channels[i]
                        
                        # Apply scaling only for analog channels
                        if 'multiplier' in ch and 'offset' in ch:
                            scaled_value = raw_value * ch['multiplier'] + ch['offset']
                        else:
                            scaled_value = raw_value
                        
                        scaled_row.append(scaled_value)
                    except (ValueError, IndexError):
                        scaled_row.append(0.0)
                
                scaled_data.append(scaled_row)
        
        return {
            'scaled_data': scaled_data,
            'column_names': column_names,
            'sample_numbers': sample_numbers,
            'timestamps_us': timestamps_us,
            'status_bytes': status_bytes if status_bytes else None
        }
    
    def get_scaled_dataframe_data(self) -> Tuple[List[str], List[List[float]], List[int]]:
        dat_data = self.read_dat()
        
        columns = ['sample_number', 'timestamp_us'] + dat_data['column_names']
        
        combined_data = []
        for i, row in enumerate(dat_data['scaled_data']):
            combined_row = [
                dat_data['sample_numbers'][i],
                dat_data['timestamps_us'][i]
            ] + row
            combined_data.append(combined_row)
        
        return columns, combined_data, dat_data['timestamps_us']
