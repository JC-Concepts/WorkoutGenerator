#!/usr/bin/env python3
"""
Generate workouts.json from workout files
Parses .zwo and .xml files to extract workout metadata
"""
import os
import json
import xml.etree.ElementTree as ET
from datetime import datetime

WORKOUTS_DIR = 'workouts'
OUTPUT_FILE = 'workouts.json'

# Alternative paths to check if workouts folder doesn't exist
ALTERNATIVE_PATHS = [
    'WOdb/zwift_workouts_all_collections_ordered_Nov20',
    '../WOdb/zwift_workouts_all_collections_ordered_Nov20',
    'WOdb',
]

# Also check parent directory for WOdb
PARENT_WOdb_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'WOdb', 'zwift_workouts_all_collections_ordered_Nov20')

ZONES = {
    1: (0, 0.55),
    2: (0.55, 0.75),
    3: (0.75, 0.90),
    4: (0.90, 1.05),
    5: (1.05, float('inf'))
}

def categorize_duration(seconds):
    """Categorize workout duration"""
    minutes = seconds / 60
    if minutes < 30:
        return 'less_30'
    elif minutes <= 45:
        return '30_45'
    elif minutes <= 60:
        return '45_60'
    elif minutes <= 90:
        return '60_90'
    else:
        return 'greater_90'

def calculate_relative_load(segments, total_duration):
    """Calculate duration-weighted relative load without assuming a user's FTP."""
    if total_duration <= 0 or not segments:
        return 0

    weighted_intensity_squared = sum(
        segment['duration'] * ((segment['power'] / 100) ** 2)
        for segment in segments
        if segment.get('duration', 0) > 0 and segment.get('power') is not None
    ) / total_duration

    return max(0, round(weighted_intensity_squared * (total_duration / 3600) * 100))

def get_primary_zone(power_values):
    """Determine primary zone based on power values"""
    if not power_values:
        return 3
    
    avg_power = sum(power_values) / len(power_values)
    
    for zone, (low, high) in ZONES.items():
        if low <= avg_power < high:
            return zone
    return 4

def parse_workout_steps(parent, total_duration, power_values, segments, repeat=1):
    """Recursively parse workout steps, expanding RepeatGroup and IntervalsT."""
    for elem in parent:
        tag = elem.tag
        if tag == 'RepeatGroup':
            # In .zwo format, RepeatGroup has a child <Repeat GroupSize="N"> containing steps
            for child in elem:
                if child.tag == 'Repeat':
                    group_size = int(float(child.get('GroupSize', child.get('groupSize', 1))))
                    parse_workout_steps(child, total_duration, power_values, segments, repeat * group_size)
                else:
                    parse_workout_steps(child, total_duration, power_values, segments, repeat)
        elif tag == 'IntervalsT':
            on_dur = float(elem.get('OnDuration', elem.get('onDuration', 0)) or 0)
            off_dur = float(elem.get('OffDuration', elem.get('offDuration', 0)) or 0)
            rep = int(float(elem.get('Repeat', elem.get('repeat', 1)) or 1))
            
            on_power_raw = elem.get('OnPower', elem.get('onPower'))
            off_power_raw = elem.get('OffPower', elem.get('offPower'))
            
            on_power = float(on_power_raw) * 100 if on_power_raw else 0
            off_power = float(off_power_raw) * 100 if off_power_raw else 0
            
            for _ in range(rep * repeat):
                if on_dur > 0:
                    total_duration[0] += int(round(on_dur))
                    power_values.append(on_power)
                    segments.append({
                        'duration': int(round(on_dur)),
                        'power': round(on_power),
                        'powerLow': round(on_power),
                        'powerHigh': round(on_power),
                        'type': tag
                    })
                if off_dur > 0:
                    total_duration[0] += int(round(off_dur))
                    power_values.append(off_power)
                    segments.append({
                        'duration': int(round(off_dur)),
                        'power': round(off_power),
                        'powerLow': round(off_power),
                        'powerHigh': round(off_power),
                        'type': tag
                    })
        else:
            duration_raw = elem.get('Duration', elem.get('duration', 0)) or 0
            duration = int(round(float(duration_raw) * repeat))
            
            power_raw = elem.get('Power', elem.get('power'))
            power_low_raw = elem.get('PowerLow')
            power_high_raw = elem.get('PowerHigh')
            
            try:
                if power_raw:
                    power = float(power_raw) * 100
                elif power_low_raw and power_high_raw:
                    power_low = float(power_low_raw) * 100
                    power_high = float(power_high_raw) * 100
                    power = (power_low + power_high) / 2
                else:
                    power = None
            except (ValueError, TypeError):
                power = None
            
            if duration > 0:
                total_duration[0] += duration
                if power is not None:
                    power_values.append(power)
                    segments.append({
                        'duration': duration,
                        'power': round(power),
                        'powerLow': round(float(power_low_raw) * 100) if power_low_raw else None,
                        'powerHigh': round(float(power_high_raw) * 100) if power_high_raw else None,
                        'type': tag
                    })

def parse_zwo_file(file_path):
    """Parse .zwo file"""
    try:
        tree = ET.parse(file_path)
        root = tree.getroot()
        
        # Handle both workout_file and workout root elements
        if root.tag == 'workout_file':
            name = root.findtext('name', 'Unknown')
            description = root.findtext('description', '')
            author = root.findtext('author', 'Unknown')
            category = root.findtext('category', '')  # Use category from XML if available
            workout = root.find('workout')
        else:
            name = root.get('name', 'Unknown')
            description = root.findtext('description', '')
            author = root.findtext('author', 'Unknown')
            category = root.findtext('category', '') or root.get('category', '')
            workout = root
        
        if workout is None:
            return None
        
        total_duration = [0]
        power_values = []
        segments = []
        
        parse_workout_steps(workout, total_duration, power_values, segments)
        total_duration = total_duration[0]
        
        if not power_values:
            power_values = [0]
            segments.append({
                'duration': total_duration,
                'power': 0,
                'powerLow': 0,
                'powerHigh': 0,
                'type': 'Unknown'
            })
        
        primary_zone = get_primary_zone([p/100 for p in power_values if p > 0])
        
        avg_power = sum(power_values) / len(power_values) if power_values else 0
        relative_load = calculate_relative_load(segments, total_duration)
        
        return {
            'name': name.strip() if name else 'Unknown',
            'description': description.strip() if description else '',
            'author': author.strip() if author else 'Unknown',
            'category_xml': category.strip() if category else '',
            'duration_seconds': total_duration,
            'duration_category': categorize_duration(total_duration),
            'tss': relative_load,
            'primary_zone': primary_zone if primary_zone else 3,
            'avg_power': round(avg_power) if avg_power else 0,
            'segments': segments
        }
    except Exception as e:
        print(f"Error parsing {file_path}: {e}")
        return None

def parse_xml_file(file_path):
    """Parse .xml file (Zwift format)"""
    return parse_zwo_file(file_path)

def get_category_from_path(file_path):
    """Extract category from file path"""
    parts = file_path.split(os.sep)
    if len(parts) >= 2:
        return parts[0]
    return 'Unknown'

def generate_manifest(workouts_dir=None):
    """Generate workouts.json from workout files"""
    global WORKOUTS_DIR
    if workouts_dir:
        WORKOUTS_DIR = workouts_dir
    
    workouts = []
    workout_id = 1
    
    print(f"Scanning {WORKOUTS_DIR} directory...")
    
    for root, dirs, files in os.walk(WORKOUTS_DIR):
        for file in files:
            if file.endswith('.zwo') or file.endswith('.xml'):
                file_path = os.path.join(root, file)
                rel_path = os.path.relpath(file_path, WORKOUTS_DIR)
                
                if file.endswith('.zwo'):
                    workout_data = parse_zwo_file(file_path)
                else:
                    workout_data = parse_xml_file(file_path)
                
                if workout_data:
                    category = get_category_from_path(rel_path)
                    
                    # Use XML category if available, otherwise clean up folder name
                    xml_category = workout_data.get('category_xml', '')
                    if xml_category:
                        final_category = xml_category
                    else:
                        # Clean up folder name - remove underscores, limit length
                        final_category = category.replace('_', ' ').title()
                        if len(final_category) > 30:
                            final_category = final_category[:30]
                    
                    workout = {
                        'id': f'workout_{workout_id:04d}',
                        'name': workout_data['name'],
                        'description': workout_data.get('description', ''),
                        'author': workout_data.get('author', 'Unknown'),
                        'category': final_category,
                        'subcategory': '',
                        'file': rel_path.replace(os.sep, '/'),
                        'duration_seconds': workout_data['duration_seconds'],
                        'duration_category': workout_data['duration_category'],
                        'tss': workout_data['tss'],
                        'primary_zone': workout_data['primary_zone'],
                        'avg_power': workout_data['avg_power'],
                        'segments': workout_data.get('segments', [])
                    }
                    
                    workouts.append(workout)
                    workout_id += 1
                    
                    if (workout_id - 1) % 100 == 0:
                        print(f"Processed {workout_id - 1} workouts...")
    
    manifest = {
        'version': datetime.now().strftime('%Y.%m.%d'),
        'lastUpdated': datetime.now().isoformat(),
        'workouts': workouts
    }
    
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, indent=2)
    
    print(f"\nManifest generated successfully!")
    print(f"Total workouts: {len(workouts)}")
    print(f"Output file: {OUTPUT_FILE}")

if __name__ == '__main__':
    # Check if workouts directory exists, try alternatives
    workouts_path = WORKOUTS_DIR
    
    if not os.path.exists(workouts_path):
        print(f"Warning: '{workouts_path}' not found. Checking alternative locations...")
        for alt_path in ALTERNATIVE_PATHS:
            if os.path.exists(alt_path):
                workouts_path = alt_path
                print(f"Found workouts at: {workouts_path}")
                break
    
    if not os.path.exists(workouts_path):
        print(f"Error: No workouts directory found!")
        print(f"Tried: {WORKOUTS_DIR}")
        for alt_path in ALTERNATIVE_PATHS:
            print(f"  - {alt_path}")
        exit(1)
    
    generate_manifest(workouts_path)
