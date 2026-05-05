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
        # Цифровой канал: index,name,phasing_id,ccitt,initial_state (5 полей)
        # Аналоговый канал COMTRADE 1999: 
        #   index,name,phasing_id,ccitt,units,multiplier,offset,min_val,max_val,norm,line_num,data_type[,status] (12-13 полей)
        # Аналоговый канал COMTRADE 2013 с полем skew:
        #   index,name,phasing_id,ccitt,units,multiplier,offset,skew,min_val,max_val,primary,secondary,PS[,status] (13-14 полей)
        is_digital = len(parts) < 10

        channel = {
            'index': int(float(parts[0])) if len(parts) > 0 and parts[0] else 0,
            'name': parts[1] if len(parts) > 1 else '',
            'phasing_id': parts[2] if len(parts) > 2 else '',
            'ccitt': parts[3] if len(parts) > 3 else '',
            'units': parts[4] if len(parts) > 4 else '',
            'multiplier': float(parts[5]) if len(parts) > 5 and parts[5] else 1.0,
            'offset': float(parts[6]) if len(parts) > 6 and parts[6] else 0.0,
            'skew': 0.0,
            'min_val': 0.0,
            'max_val': 0.0,
            'primary': 1.0,
            'secondary': 1.0,
            'ps_indicator': 'S',
            'norm': 1.0,
            'line_num': 1,
            'data_type': 'S',
            'status': ''
        }

        if not is_digital:
            # Определяем формат по последнему полю и структуре
            # COMTRADE 2013: последнее поле - PS (P или S), предпоследнее - secondary (число)
            # COMTRADE 1999: последнее поле - data_type (S/I/F/D) или status
            
            if len(parts) >= 14:
                # COMTRADE 2013 с полем skew и status
                # index,name,phasing_id,ccitt,units,multiplier,offset,skew,min_val,max_val,primary,secondary,PS,status
                channel['skew'] = float(parts[7]) if len(parts) > 7 and parts[7] else 0.0
                channel['min_val'] = float(parts[8]) if len(parts) > 8 and parts[8] else 0.0
                channel['max_val'] = float(parts[9]) if len(parts) > 9 and parts[9] else 0.0
                channel['primary'] = float(parts[10]) if len(parts) > 10 and parts[10] else 1.0
                channel['secondary'] = float(parts[11]) if len(parts) > 11 and parts[11] else 1.0
                channel['ps_indicator'] = parts[12] if len(parts) > 12 else 'S'
                channel['status'] = parts[13] if len(parts) > 13 else ''
            elif len(parts) == 13:
                # Проверяем, COMTRADE 2013 или 1999
                # В COMTRADE 2013 parts[12] = PS (P или S), parts[11] = secondary (число)
                # В COMTRADE 1999 parts[12] = status или data_type
                last_field = parts[12].upper() if len(parts) > 12 else ''
                is_ps_format = last_field in ['P', 'S']
                
                # Дополнительно проверяем parts[11] - в COMTRADE 2013 это число (secondary)
                try:
                    secondary_val = float(parts[11]) if len(parts) > 11 else None
                    is_secondary_number = secondary_val is not None
                except ValueError:
                    is_secondary_number = False
                
                if is_ps_format and is_secondary_number:
                    # COMTRADE 2013 с полем skew без status
                    # index,name,phasing_id,ccitt,units,multiplier,offset,skew,min_val,max_val,primary,secondary,PS
                    channel['skew'] = float(parts[7]) if len(parts) > 7 and parts[7] else 0.0
                    channel['min_val'] = float(parts[8]) if len(parts) > 8 and parts[8] else 0.0
                    channel['max_val'] = float(parts[9]) if len(parts) > 9 and parts[9] else 0.0
                    channel['primary'] = float(parts[10]) if len(parts) > 10 and parts[10] else 1.0
                    channel['secondary'] = float(parts[11]) if len(parts) > 11 and parts[11] else 1.0
                    channel['ps_indicator'] = parts[12]
                else:
                    # COMTRADE 1999 с status
                    # index,name,phasing_id,ccitt,units,multiplier,offset,min_val,max_val,norm,line_num,data_type,status
                    channel['min_val'] = float(parts[7]) if len(parts) > 7 and parts[7] else 0.0
                    channel['max_val'] = float(parts[8]) if len(parts) > 8 and parts[8] else 0.0
                    channel['norm'] = float(parts[9]) if len(parts) > 9 and parts[9] else 1.0
                    channel['line_num'] = int(float(parts[10])) if len(parts) > 10 and parts[10] else 1
                    channel['data_type'] = parts[11] if len(parts) > 11 else 'S'
                    channel['status'] = parts[12] if len(parts) > 12 else ''
            elif len(parts) == 12:
                # COMTRADE 1999 без status:
                # index,name,phasing_id,ccitt,units,multiplier,offset,min_val,max_val,norm,line_num,data_type
                channel['min_val'] = float(parts[7]) if len(parts) > 7 and parts[7] else 0.0
                channel['max_val'] = float(parts[8]) if len(parts) > 8 and parts[8] else 0.0
                channel['norm'] = float(parts[9]) if len(parts) > 9 and parts[9] else 1.0
                channel['line_num'] = int(float(parts[10])) if len(parts) > 10 and parts[10] else 1
                channel['data_type'] = parts[11] if len(parts) > 11 else 'S'
        
        channel['is_analog'] = channel['data_type'].upper() in ['S', 'I', 'F'] or (
            'A' in channel.get('phasing_id', '') and channel['data_type'].upper() != 'D'
        )
        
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
            Dictionary containing:
            - header: Information about each row (sample number, timestamp, status)
            - data: 2D array of raw values (samples x channels)
            - scaled_data: 2D array of scaled values using multiplier and offset
            - column_names: List of column names with units
            - timestamps: Array of timestamps for each sample
            - metadata: Reference to CFG data used for scaling
        """
        if self._cfg_data is None:
            self.read_cfg
        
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
        if self._dat_data is None:
            self.read_dat()
        
        dat_data = self._dat_data
        columns = ['sample_number', 'timestamp_us'] + dat_data['column_names']
        
        combined_data = []
        for i, row in enumerate(dat_data['scaled_data']):
            combined_row = [
                dat_data['header']['sample_numbers'][i],
                dat_data['header']['timestamps_us'][i]
            ] + row
            combined_data.append(combined_row)
        
        return columns, combined_data, dat_data['header']['timestamps_us']
