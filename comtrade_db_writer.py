"""
Comtrade Database Writer Module
"""

import sqlite3
from typing import Dict, List, Any, Optional
from pathlib import Path


class ComtradeDatabaseWriter:
    def __init__(self, db_path: str):
        self.db_path = Path(db_path)
        if self.db_path.exists():
            self.db_path.unlink()
        self.conn: Optional[sqlite3.Connection] = None
    
    def connect(self) -> sqlite3.Connection:
        if self.conn is None:
            self.conn = sqlite3.connect(str(self.db_path))
        return self.conn
    
    def close(self):
        if self.conn:
            self.conn.close()
            self.conn = None
    
    def _sanitize_column_name(self, name: str) -> str:
        sanitized = ''
        for char in name:
            if char.isalnum() or char == '_':
                sanitized += char
            else:
                sanitized += '_'
        
        if sanitized and sanitized[0].isdigit():
            sanitized = 'col_' + sanitized
        
        return sanitized
    
    def create_table_for_comtrade(self, table_name: str, cfg_data: Dict[str, Any]) -> str:
        channels = cfg_data.get('channels', [])
        
        columns = [
            'id INTEGER PRIMARY KEY AUTOINCREMENT',
            'sample_number INTEGER',
            'timestamp_us INTEGER'
        ]
        
        for ch in channels:
            col_name = f"{ch['name']}__{ch['units']}" if ch.get('units') else ch['name']
            safe_col_name = self._sanitize_column_name(col_name)
            col_type = 'REAL' if ch.get('is_analog', True) else 'INTEGER'
            columns.append(f'"{safe_col_name}" {col_type}')
        
        if cfg_data.get('flags', '').strip():
            columns.append('status_byte INTEGER')
        
        create_sql = f'CREATE TABLE IF NOT EXISTS "{table_name}" (\n    ' + ',\n    '.join(columns) + '\n)'
        
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(create_sql)
        conn.commit()
        
        return create_sql
    
    def write_comtrade_data(self, table_name: str, dat_data: Dict[str, Any], 
                           cfg_data: Dict[str, Any]) -> int:
        conn = self.connect()
        cursor = conn.cursor()
        
        channels = cfg_data.get('channels', [])
        column_names = dat_data.get('column_names', [])
        scaled_data = dat_data.get('scaled_data', [])
        sample_numbers = dat_data.get('header', {}).get('sample_numbers', [])
        timestamps = dat_data.get('header', {}).get('timestamps_us', [])
        status_bytes = dat_data.get('header', {}).get('status_bytes', None)
        
        insert_columns = ['sample_number', 'timestamp_us']
        
        for ch in channels:
            col_name = f"{ch['name']}__{ch['units']}" if ch.get('units') else ch['name']
            insert_columns.append(self._sanitize_column_name(col_name))
        
        if status_bytes:
            insert_columns.append('status_byte')
        
        placeholders = ', '.join(['?' for _ in insert_columns])
        quoted_columns = ', '.join([f'"{col}"' for col in insert_columns])
        
        insert_sql = f'INSERT INTO "{table_name}" ({quoted_columns}) VALUES ({placeholders})'
        
        rows_inserted = 0
        batch_size = 1000
        batch = []
        
        has_status = status_bytes is not None and len(status_bytes) > 0
        
        for i in range(len(scaled_data)):
            row = [
                sample_numbers[i] if i < len(sample_numbers) else 0,
                timestamps[i] if i < len(timestamps) else 0
            ]
            
            for value in scaled_data[i]:
                row.append(value)
            
            if has_status and i < len(status_bytes):
                row.append(status_bytes[i])
            
            batch.append(row)
            
            if len(batch) >= batch_size:
                cursor.executemany(insert_sql, batch)
                rows_inserted += len(batch)
                batch = []
        
        if batch:
            cursor.executemany(insert_sql, batch)
            rows_inserted += len(batch)
        
        conn.commit()
        
        return rows_inserted
    
    def write_comtrade_metadata(self, metadata_table: str, cfg_data: Dict[str, Any], 
                               dat_metadata: Dict[str, Any]) -> int:
        conn = self.connect()
        cursor = conn.cursor()
        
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
        
        start_time_str = cfg_data['start_time'].isoformat() if cfg_data.get('start_time') else ''
        end_time_str = cfg_data['end_time'].isoformat() if cfg_data.get('end_time') else ''
        
        insert_sql = f'''
        INSERT INTO "{metadata_table}" (
            record_name, version, standard_version, total_channels,
            analog_channels, digital_channels, frequency, sample_rate,
            num_rates, num_samples, start_time, end_time, data_format,
            cfg_file, dat_file
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        '''
        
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
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(f'DROP TABLE IF EXISTS "{table_name}"')
        conn.commit()
