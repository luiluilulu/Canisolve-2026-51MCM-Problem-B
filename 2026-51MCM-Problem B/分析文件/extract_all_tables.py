"""
Extract ALL markdown tables from ALL .md files into CSV.
Skips tables already in csv_tables/ (01-10 from Q2 file).
"""
import csv, re, os, hashlib

MD_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_DIR = os.path.join(MD_DIR, "csv_tables")
os.makedirs(CSV_DIR, exist_ok=True)

def clean_cell(cell):
    """Strip markdown formatting, keep readable text."""
    cell = cell.strip()
    # Remove bold **...**
    cell = re.sub(r'\*\*+', '', cell)
    # Remove math $...$ and $$...$$
    cell = re.sub(r'\$\$?[^$]+\$\$?', '', cell)
    # Remove \( ... \)
    cell = re.sub(r'\\\([^)]*\\\)', '', cell)
    # Remove HTML
    cell = re.sub(r'<[^>]+>', '', cell)
    # Remove backslash commands
    cell = re.sub(r'\\[a-zA-Z]+', '', cell)
    # Remove leftover { } braces from LaTeX
    cell = cell.replace('{', '').replace('}', '')
    return cell.strip()

def extract_tables(filepath):
    """Extract all tables from a markdown file as list of (header, rows)."""
    with open(filepath, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    tables = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith('|') and not re.match(r'^\|[-\s:|]+\|$', line):
            if i + 1 < len(lines) and re.match(r'^\|[-\s:|]+\|$', lines[i+1].strip()):
                header = line
                j = i + 2
                rows = []
                while j < len(lines):
                    row_line = lines[j].strip()
                    if row_line.startswith('|'):
                        rows.append(row_line)
                        j += 1
                    else:
                        break
                tables.append((i+1, header, rows))  # line number, header, rows
                i = j
                continue
        i += 1
    return tables

def header_to_cols(header):
    """Parse markdown header row into column names."""
    h = header.strip()
    if h.startswith('|'): h = h[1:]
    if h.endswith('|'): h = h[:-1]
    return [clean_cell(c) for c in h.split('|')]

def row_to_cols(row):
    """Parse markdown data row into values."""
    r = row.strip()
    if r.startswith('|'): r = r[1:]
    if r.endswith('|'): r = r[:-1]
    return [clean_cell(c) for c in r.split('|')]

def table_signature(header, rows):
    """Create a short hash to detect duplicate tables."""
    content = header + ''.join(rows)
    return hashlib.md5(content.encode('utf-8')).hexdigest()[:8]

# Get existing CSV signatures
existing_sigs = set()
for fname in os.listdir(CSV_DIR):
    if fname.endswith('.csv'):
        fpath = os.path.join(CSV_DIR, fname)
        with open(fpath, 'r', encoding='utf-8-sig') as f:
            content = f.read()
            existing_sigs.add(hashlib.md5(content.encode('utf-8')).hexdigest()[:8])

# Short name mapping for source files
def short_name(filename):
    """Q2_xxx, Q3_xxx, etc."""
    base = os.path.splitext(filename)[0]
    # Map to short prefixes
    if base.startswith('00_'):
        return '00_Term'
    elif base.startswith('01_'):
        return '01_Q1'
    elif base.startswith('02_') and not base.startswith('02A') and not base.startswith('02B'):
        return '02_Q2'  # already exported
    elif base.startswith('02A'):
        return '02A_SGS'
    elif base.startswith('02B'):
        return '02B_LB'
    elif base.startswith('03_') and not base.startswith('03A'):
        return '03_Q3'
    elif base.startswith('03A_') and '审查' in base:
        return '03A_Review'
    elif base.startswith('03A_') and '提纲' in base:
        return '03A_Outline'
    elif base.startswith('04_') and not base.startswith('04A'):
        return '04_Q4'
    elif base.startswith('04A'):
        return '04A_Review'
    elif 'ProblemB' in base:
        return 'PB_Review'
    elif '算法参数' in base:
        return 'Algo_Params'
    elif '参考序列' in base:
        return 'Ref_Seq'
    elif 'README' in base:
        return 'README'
    else:
        return base[:20]

# Process all MD files
md_files = sorted([f for f in os.listdir(MD_DIR) if f.endswith('.md')])
counter = 11  # start after existing 01-10
exported = 0
skipped = 0

for md_file in md_files:
    filepath = os.path.join(MD_DIR, md_file)
    tables = extract_tables(filepath)
    if not tables:
        continue

    prefix = short_name(md_file)

    for tbl_idx, (line_no, header, rows) in enumerate(tables):
        sig = table_signature(header, rows)

        if sig in existing_sigs:
            skipped += 1
            continue

        headers = header_to_cols(header)
        data = [row_to_cols(r) for r in rows]

        # Generate filename: counter + prefix + first header col hint
        first_col = headers[0] if headers else f"col{tbl_idx}"
        safe = re.sub(r'[\\/*?:"<>|]', '', first_col)[:30].replace(' ', '_')

        fname = f"{counter:02d}_{prefix}_{safe}.csv"
        fpath = os.path.join(CSV_DIR, fname)

        with open(fpath, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for row in data:
                writer.writerow(row)

        existing_sigs.add(sig)
        exported += 1
        counter += 1

print(f"Exported: {exported} new tables")
print(f"Skipped (duplicates): {skipped}")
print(f"Total CSV files now: {counter - 1}")
