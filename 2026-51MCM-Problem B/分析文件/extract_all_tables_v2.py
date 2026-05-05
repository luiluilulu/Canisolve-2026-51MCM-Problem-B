"""
Extract all tables with descriptive names from nearest markdown heading.
"""
import csv, re, os, hashlib

MD_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_DIR = os.path.join(MD_DIR, "csv_tables")
os.makedirs(CSV_DIR, exist_ok=True)

def clean(s):
    s = s.strip()
    s = re.sub(r'\*\*+', '', s)
    s = re.sub(r'\$\$?[^$]+\$\$?', '', s)
    s = re.sub(r'\\\([^)]*\\\)', '', s)
    s = re.sub(r'<[^>]+>', '', s)
    s = re.sub(r'\\[a-zA-Z]+', '', s)
    s = s.replace('{', '').replace('}', '')
    s = re.sub(r'[\\/*?:"<>|]', '', s)
    return s.strip()

def header_to_cols(h):
    h = h.strip()
    if h.startswith('|'): h = h[1:]
    if h.endswith('|'): h = h[:-1]
    return [clean(c) for c in h.split('|')]

def row_to_cols(r):
    r = r.strip()
    if r.startswith('|'): r = r[1:]
    if r.endswith('|'): r = r[:-1]
    return [clean(c) for c in r.split('|')]

def find_nearest_heading(lines, table_start_line):
    """Find nearest ## or ### heading before table_start_line (1-indexed)."""
    best = None
    for i in range(table_start_line - 2, -1, -1):
        stripped = lines[i].strip()
        if stripped.startswith('### '):
            return stripped[4:].strip()
        if stripped.startswith('## '):
            return stripped[3:].strip()
    return ""

def extract_all(filepath):
    with open(filepath, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    tables = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith('|') and not re.match(r'^\|[-\s:|]+\|$', line):
            if i + 1 < len(lines) and re.match(r'^\|[-\s:|]+\|$', lines[i+1].strip()):
                heading = find_nearest_heading(lines, i + 1)
                header = line
                j = i + 2
                rows = []
                while j < len(lines):
                    rl = lines[j].strip()
                    if rl.startswith('|'):
                        rows.append(rl)
                        j += 1
                    else:
                        break
                tables.append((heading, header, rows))
                i = j
                continue
        i += 1
    return tables

def make_safe_name(text, maxlen=40):
    """Shorten and remove special chars for filename."""
    return re.sub(r'\s+', '_', clean(text))[:maxlen]

# Source name map
def src_prefix(fname):
    b = os.path.splitext(fname)[0]
    m = {
        '00_术语符号表与通用建模框架': '00_Term',
        '01_问题一_A车间单班组调度': '01_Q1',
        '02_问题二_五车间单班组调度': '02_Q2',
        '02A_问题二_SGS优先级函数与参数说明': '02A_SGS',
        '02B_问题二_下界重算与优化诊断': '02B_LB',
        '03_问题三_双班组协同调度': '03_Q3',
        '03A_问题三_纯数学模型与写作提纲': '03A_Outline',
        '03A_问题三_数学模型审查与写作指南': '03A_Review',
        '04_问题四_购置调度联合': '04_Q4',
        '04_泛用购置调度联合优化模型_v2': '04_General',
        '04A_问题四_审查报告': '04A_Review',
        'ProblemB_审查报告': 'PB_Review',
        '算法参数汇总': 'AlgoPar',
        '参考序列_原理与来源说明': 'RefSeq',
        'README': 'README',
    }
    return m.get(b, b[:20])

# Get existing sigs
existing_sigs = set()
for fn in os.listdir(CSV_DIR):
    if fn.endswith('.csv'):
        with open(os.path.join(CSV_DIR, fn), 'r', encoding='utf-8-sig') as f:
            existing_sigs.add(hashlib.md5(f.read().encode('utf-8')).hexdigest()[:8])

counter = 11
exported = 0
skipped = 0

md_files = sorted([f for f in os.listdir(MD_DIR) if f.endswith('.md')])

for md_file in md_files:
    filepath = os.path.join(MD_DIR, md_file)
    tables = extract_all(filepath)
    if not tables:
        continue

    src = src_prefix(md_file)
    # Track names within this source to avoid file collisions
    used_names = set()

    for heading, header, rows in tables:
        sig = hashlib.md5((header + ''.join(rows)).encode('utf-8')).hexdigest()[:8]
        if sig in existing_sigs:
            skipped += 1
            continue

        headers = header_to_cols(header)
        data = [row_to_cols(r) for r in rows]

        # Build descriptive name: heading > first 2 header cols > fallback
        if heading:
            name_part = make_safe_name(heading, 35)
        else:
            h0 = make_safe_name(headers[0], 15) if headers else "table"
            h1 = make_safe_name(headers[1], 15) if len(headers) > 1 else ""
            name_part = f"{h0}_{h1}" if h1 else h0

        # Ensure unique
        base = name_part
        dedup = 0
        while name_part in used_names:
            dedup += 1
            name_part = f"{base}_{dedup}"
        used_names.add(name_part)

        fname = f"{counter:02d}_{src}_{name_part}.csv"
        fpath = os.path.join(CSV_DIR, fname)

        with open(fpath, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for row in data:
                writer.writerow(row)

        existing_sigs.add(sig)
        exported += 1
        counter += 1

print(f"Exported: {exported}  |  Skipped dupes: {skipped}  |  Total: {counter - 1}")
