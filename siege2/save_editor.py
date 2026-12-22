import argparse
import configparser
import datetime
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import urllib.parse

PROGRESS_KEY = 'archerySiege.progress'
SETTINGS_KEY = 'archerySiege.settings'
LEVELS = ['Level 1 - The walls', 'Level 2 - The king', 'Level 3 - Cannons', 'Level 4 - Hold the walls', 'Level 5 - Night attack', 'Level 6 - Forest ambush', 'Level 7 - The Japanese invasion', 'Level 8 - The Ottoman siege']
FACTIONS = {'west': 'European West', 'east': 'European East', 'mongol': 'Mongol', 'japan': 'Japanese', 'korea': 'Korean', 'moldova': 'Moldavian', 'ottoman': 'Ottoman'}
DIFFICULTIES = ['easy', 'normal', 'hard']
SPEEDS = {0.7: 'Slow', 1.0: 'Normal', 1.4: 'Fast', 1.9: 'Very fast'}
FIREFOX_DIR = os.path.expandvars(r'%APPDATA%\Mozilla\Firefox')
USAGE_COOKIE = 0x420A420A
BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'firefox_save_backups')


def snappy_decompress(b):
    i = n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        shift += 7
        if c < 0x80:
            break
    out = bytearray()
    while i < len(b):
        t = b[i]
        i += 1
        kind = t & 3
        if kind == 0:
            ln = t >> 2
            if ln >= 60:
                nb = ln - 59
                ln = int.from_bytes(b[i:i + nb], 'little')
                i += nb
            ln += 1
            out += b[i:i + ln]
            i += ln
            continue
        if kind == 1:
            ln = ((t >> 2) & 7) + 4
            off = ((t >> 5) << 8) | b[i]
            i += 1
        elif kind == 2:
            ln = (t >> 2) + 1
            off = int.from_bytes(b[i:i + 2], 'little')
            i += 2
        else:
            ln = (t >> 2) + 1
            off = int.from_bytes(b[i:i + 4], 'little')
            i += 4
        for _ in range(ln):
            out.append(out[-off])
    if len(out) != n:
        raise ValueError('damaged compressed value')
    return bytes(out)


def utf16_len(s):
    return len(s.encode('utf-16-le')) // 2


def decode_value(value, conversion, compression):
    if compression == 1:
        value = snappy_decompress(value)
    return value.decode('utf-8') if conversion == 1 else value.decode('utf-16-le')


def firefox_running():
    try:
        out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq firefox.exe', '/NH'], capture_output=True, text=True).stdout
    except OSError:
        return False
    return 'firefox.exe' in out.lower()


def find_profiles():
    ini = configparser.ConfigParser(strict=False)
    ini.read(os.path.join(FIREFOX_DIR, 'profiles.ini'), encoding='utf-8')
    installs = configparser.ConfigParser(strict=False)
    installs.read(os.path.join(FIREFOX_DIR, 'installs.ini'), encoding='utf-8')
    defaults = {installs[s].get('Default') for s in installs.sections() if installs[s].get('Default')}
    profiles = []
    for s in ini.sections():
        if not s.startswith('Profile') or 'Path' not in ini[s]:
            continue
        rel = ini[s].get('IsRelative', '1') == '1'
        path = os.path.join(FIREFOX_DIR, ini[s]['Path']) if rel else ini[s]['Path']
        profiles.append((ini[s].get('Name', s), os.path.normpath(path), ini[s]['Path'] in defaults))
    return profiles


class Store:
    def __init__(self, folder):
        self.folder = folder
        self.db = os.path.join(folder, 'ls', 'data.sqlite')
        self.usage_file = os.path.join(folder, 'ls', 'usage')
        with sqlite3.connect(self.db) as c:
            row = c.execute('SELECT origin FROM database').fetchone()
        self.origin = row[0] if row else os.path.basename(folder)

    def read(self):
        out = {PROGRESS_KEY: None, SETTINGS_KEY: None}
        with sqlite3.connect(self.db) as c:
            for key, conv, comp, value in c.execute('SELECT key, conversion_type, compression_type, value FROM data'):
                if key in out:
                    try:
                        out[key] = json.loads(decode_value(value, conv, comp))
                    except (ValueError, UnicodeDecodeError):
                        out[key] = None
        return out

    def backup(self):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        name = ''.join(ch if ch.isalnum() or ch in '.-' else '_' for ch in os.path.basename(self.folder))[-80:]
        dest = os.path.join(BACKUP_DIR, f'{stamp}_{name}')
        os.makedirs(dest, exist_ok=True)
        shutil.copy2(self.db, dest)
        if os.path.isfile(self.usage_file):
            shutil.copy2(self.usage_file, dest)

    def write(self, key, obj):
        self.backup()
        with sqlite3.connect(self.db) as c:
            if obj is None:
                c.execute('DELETE FROM data WHERE key = ?', (key,))
            else:
                text = json.dumps(obj, separators=(',', ':'), ensure_ascii=False)
                c.execute('INSERT OR REPLACE INTO data (key, utf16_length, conversion_type, compression_type, last_access_time, value) '
                          'VALUES (?, ?, 1, 0, 0, ?)', (key, utf16_len(text), text.encode('utf-8')))
            usage = sum(utf16_len(k) + n for k, n in c.execute('SELECT key, utf16_length FROM data'))
            c.execute('UPDATE database SET usage = ?', (usage,))
        with open(self.usage_file, 'wb') as f:
            f.write(struct.pack('>IQ', USAGE_COOKIE, usage))


def find_stores(profile):
    base = os.path.join(profile, 'storage', 'default')
    found = []
    if not os.path.isdir(base):
        return found
    for name in sorted(os.listdir(base)):
        db = os.path.join(base, name, 'ls', 'data.sqlite')
        if not os.path.isfile(db):
            continue
        try:
            with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as c:
                hit = c.execute("SELECT 1 FROM data WHERE key LIKE 'archerySiege.%' LIMIT 1").fetchone()
        except sqlite3.Error:
            continue
        if hit:
            store = Store(os.path.join(base, name))
            if store.origin.startswith('file:///'):
                local = urllib.parse.unquote(store.origin[8:])
                if not os.path.isfile(local):
                    continue
            found.append(store)
    return found


def describe(data):
    p = data.get(PROGRESS_KEY)
    if not p:
        prog = 'nothing saved (starts at level 1, levels and enemy army locked)'
    else:
        lvl = max(0, min(len(LEVELS) - 1, int(p.get('maxLvl', 0))))
        prog = f'up to {LEVELS[lvl]}, ' + ('all levels finished' if p.get('allDone') else 'not finished')
    s = data.get(SETTINGS_KEY)
    if not s:
        sets = 'nothing saved'
    else:
        sets = (f"{s.get('diff')}, friendly fire {'on' if s.get('ff') else 'off'}, "
                f"{FACTIONS.get(s.get('pFac'), s.get('pFac'))} vs {FACTIONS.get(s.get('eFac'), s.get('eFac'))}, "
                f"{LEVELS[max(0, min(len(LEVELS) - 1, int(s.get('level', 0))))]}, mouse {SPEEDS.get(float(s.get('sens', 1)), s.get('sens'))}")
    return f'  Progress: {prog}\n  Menu settings (CrazyGames version): {sets}'


def choose(prompt, options, default=None):
    for i, (_, label) in enumerate(options, 1):
        print(f'    {i}) {label}')
    while True:
        a = input(f'  {prompt}' + (f' [{default}]' if default else '') + ': ').strip()
        if not a and default:
            a = str(default)
        if a.isdigit() and 1 <= int(a) <= len(options):
            return options[int(a) - 1][0]
        print('  Please type one of the numbers above.')


def edit_settings(current):
    s = dict(current or {'diff': 'normal', 'ff': False, 'pFac': 'west', 'eFac': 'east', 'level': 0, 'sens': 1})
    print('\n  Difficulty')
    s['diff'] = choose('Choose', [(d, d.capitalize()) for d in DIFFICULTIES], DIFFICULTIES.index(s['diff']) + 1 if s.get('diff') in DIFFICULTIES else 2)
    print('\n  Friendly fire')
    s['ff'] = choose('Choose', [(False, 'Off'), (True, 'On')], 2 if s.get('ff') else 1)
    keys = list(FACTIONS)
    print('\n  Your army')
    s['pFac'] = choose('Choose', [(k, FACTIONS[k]) for k in keys], keys.index(s['pFac']) + 1 if s.get('pFac') in keys else 1)
    others = [k for k in keys if k != s['pFac']]
    print('\n  Enemy army')
    s['eFac'] = choose('Choose', [(k, FACTIONS[k]) for k in others], others.index(s['eFac']) + 1 if s.get('eFac') in others else 1)
    print('\n  Level')
    s['level'] = choose('Choose', list(enumerate(LEVELS)), int(s.get('level', 0)) + 1)
    speeds = list(SPEEDS)
    sens = float(s.get('sens', 1))
    print('\n  Mouse speed')
    s['sens'] = choose('Choose', [(v, SPEEDS[v]) for v in speeds], speeds.index(sens) + 1 if sens in speeds else 2)
    return s


def pick_profile(arg):
    if arg:
        return arg
    profiles = [p for p in find_profiles() if os.path.isdir(os.path.join(p[1], 'storage', 'default'))]
    if not profiles:
        sys.exit('No Firefox profile with saved site data was found.')
    with_game = [p for p in profiles if find_stores(p[1])]
    pool = with_game or profiles
    if len(pool) == 1:
        return pool[0][1]
    print('\n  Firefox profiles')
    return choose('Choose', [(p[1], f"{p[0]}{' (default)' if p[2] else ''}{' - has game saves' if p in with_game else ''}") for p in pool])


def main():
    ap = argparse.ArgumentParser(description='Change the progress and settings Archery Siege saves in Firefox.')
    ap.add_argument('--profile-dir', help='Firefox profile folder (default: found automatically)')
    a = ap.parse_args()

    print('\nArchery Siege save editor for Firefox')
    profile = pick_profile(a.profile_dir)
    stores = find_stores(profile)
    if not stores:
        sys.exit('\n  No Archery Siege save was found in this Firefox profile.\n'
                 '  Firefox keeps a separate save for every game file. Open the game file in Firefox,\n'
                 '  win a level once (the CrazyGames copy also saves when a battle starts), close Firefox and run this again.')
    if len(stores) == 1:
        store = stores[0]
    else:
        print('\n  The game was opened from several places. Which one do you want to change?')
        store = choose('Choose', [(s, s.origin) for s in stores])
    print(f'\n  Game: {store.origin}')

    while True:
        data = store.read()
        print('\n' + describe(data))
        print('\n  What do you want to do?')
        act = choose('Choose', [
            ('unlock', 'Unlock everything (all levels and enemy army)'),
            ('level', 'Set the highest unlocked level'),
            ('reset', 'Reset progress (back to level 1)'),
            ('settings', 'Change the menu settings (CrazyGames version)'),
            ('clear', 'Delete the menu settings'),
            ('raw', 'Show the raw saved data'),
            ('quit', 'Quit'),
        ])
        if act == 'quit':
            break
        if act == 'raw':
            print('\n' + json.dumps(data, indent=2, ensure_ascii=False))
            continue
        while firefox_running():
            input('\n  Firefox is open. Close every Firefox window, then press Enter (Ctrl+C to stop)... ')
        if act == 'unlock':
            store.write(PROGRESS_KEY, {'maxLvl': len(LEVELS) - 1, 'allDone': True})
        elif act == 'level':
            print('\n  Highest unlocked level')
            lvl = choose('Choose', list(enumerate(LEVELS)))
            store.write(PROGRESS_KEY, {'maxLvl': lvl, 'allDone': bool((data.get(PROGRESS_KEY) or {}).get('allDone'))})
        elif act == 'reset':
            if input('  Reset progress? Type yes to confirm: ').strip().lower() != 'yes':
                print('  Nothing changed.')
                continue
            store.write(PROGRESS_KEY, None)
        elif act == 'settings':
            store.write(SETTINGS_KEY, edit_settings(data.get(SETTINGS_KEY)))
        elif act == 'clear':
            store.write(SETTINGS_KEY, None)
        print('  Saved. Open the game in Firefox to see the change.')


if __name__ == '__main__':
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print()
