import csv
import re
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
md_path = os.path.join(BASE_DIR, "02_问题二_五车间单班组调度.md")
out_dir = os.path.join(BASE_DIR, "csv_tables")

os.makedirs(out_dir, exist_ok=True)

with open(md_path, "r", encoding="utf-8") as f:
    lines = f.readlines()

# Extract table blocks
tables = []
i = 0
while i < len(lines):
    line = lines[i].strip()
    if line.startswith("|") and not line.startswith("|---"):
        # start of a header line
        # check if next line is separator
        if i + 1 < len(lines) and re.match(r"^\|[-\s|:]+\|$", lines[i + 1].strip()):
            header = line
            sep = lines[i + 1].strip()
            j = i + 2
            rows = []
            while j < len(lines):
                row_line = lines[j].strip()
                if row_line.startswith("|"):
                    rows.append(row_line)
                    j += 1
                else:
                    break
            tables.append((header, sep, rows))
            i = j
            continue
    i += 1

print(f"Found {len(tables)} tables")

def clean_cell(cell):
    """Remove markdown formatting from a cell, keep text."""
    # Remove bold/italic
    cell = re.sub(r'\*\*+', '', cell)
    # Remove math $...$
    cell = re.sub(r'\$[^$]+\$', '', cell)
    # Remove HTML tags
    cell = re.sub(r'<[^>]+>', '', cell)
    # Remove backslash-boxed
    cell = re.sub(r'\\boxed\{([^}]*)\}', r'\1', cell)
    # Remove leading/trailing whitespace
    cell = cell.strip()
    return cell

def extract_cols(header_or_row):
    """Extract column values from a markdown table row."""
    # Remove leading/trailing |
    line = header_or_row.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    cols = line.split("|")
    return [clean_cell(c) for c in cols]

for idx, (header, sep, rows) in enumerate(tables):
    headers = extract_cols(header)

    # Determine alignment from separator
    aligns = []
    sep_line = sep.strip()
    if sep_line.startswith("|"):
        sep_line = sep_line[1:]
    if sep_line.endswith("|"):
        sep_line = sep_line[:-1]
    for s in sep_line.split("|"):
        s = s.strip()
        if s.startswith(":") and s.endswith(":"):
            aligns.append("center")
        elif s.endswith(":"):
            aligns.append("right")
        else:
            aligns.append("left")

    data_rows = [extract_cols(r) for r in rows]

    # Generate file name based on first header col
    first_header = headers[0] if headers else f"col0"
    # Shorten: remove special chars for filename
    safe_name = re.sub(r'[\\/*?:"<>|]', '', first_header)
    safe_name = safe_name.replace(' ', '_')[:40]

    csv_path = os.path.join(out_dir, f"table_{idx+1:02d}_{safe_name}.csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        for row in data_rows:
            writer.writerow(row)
    print(f"  -> {os.path.basename(csv_path)}  ({len(data_rows)} rows)")
