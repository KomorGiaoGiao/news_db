#!/usr/bin/env python3
"""Person research report validation. Run before publishing."""
import re, sys, os

EMOJI_RE = re.compile(r'[\U0001F000-\U0001FFFF\u2600-\u27BF\u2700-\u27BF]')

def has_emoji(text):
    return bool(EMOJI_RE.search(text))

def validate(filepath):
    if not os.path.exists(filepath):
        print(f"Error: file not found: {filepath}")
        sys.exit(1)

    with open(filepath, 'r', encoding='utf-8', errors='replace') as f:
        content = f.read()
        lines = content.split('\n')

    errors = 0
    size = len(content.encode('utf-8'))
    print(f"File: {filepath} ({size}B, {len(lines)} lines)\n")

    # 1. Keywords in first 10 lines
    first10 = '\n'.join(lines[:10])
    keyword_lines = [l for l in lines[:15] if l.startswith('**关键字**：') or l.startswith('> **关键字**：')]
    legacy_keyword_lines = [l for l in lines[:15] if l.startswith('关键词') or l.startswith('**关键词**') or l.startswith('> **关键词**')]
    if len(keyword_lines) == 1:
        print("  keyword check: found in first 10 lines")
    else:
        print(f"  keyword check: expected exactly one `**关键字**：` line in first 15 lines, found {len(keyword_lines)}")
        errors += 1
    if legacy_keyword_lines:
        print("  keyword check: legacy `关键词` line found; use only `**关键字**：`")
        errors += 1

    # 2. Required institution line in article header
    institution_line = next((l for l in lines[:5] if l.startswith('> **所属机构**：')), '')
    if institution_line:
        institution = institution_line.replace('> **所属机构**：', '').strip()
        if institution and institution not in ('{所属机构名}', '数据库中的机构字段'):
            print(f"  institution check: found ({institution[:60]})")
        else:
            print("  institution check: empty or placeholder")
            errors += 1
    else:
        print("  institution check: missing `> **所属机构**：` in first 5 lines")
        errors += 1

    # 3. emoji check on ## headings
    for line in lines:
        if line.startswith('## '):
            h = line[3:].strip()
            if not has_emoji(h):
                print(f"  emoji check: heading missing emoji: {h[:40]}")
                errors += 1

    # 3b. emoji check on H3/H4 headings
    for line in lines:
        if line.startswith('### ') or line.startswith('#### '):
            h = line.lstrip('#').strip()
            if not has_emoji(h):
                print(f"  emoji check: H3/H4 missing emoji: {h[:60]}")
                errors += 1

    # 4. Mermaid block check
    mermaid = content.count('mermaid')
    if mermaid > 0:
        backticks = content.count('```')
        if backticks % 2 != 0:
            print(f"  mermaid check: unbalanced backticks ({backticks})")
            errors += 1

    # 5. Placeholder text
    if '{{' in content:
        c = content.count('{{')
        print(f"  placeholder check: {c} placeholder(s) found")
        errors += 1
    else:
        print("  placeholder check: none found")

    # 6. Required sections
    required = ['核心人物信息卡', '人物背景', '教育背景', '职业经历', '投资风格', '核心成就', '信息来源']
    for r in required:
        found = False
        for line in lines:
            if line.startswith('## ') and r in line:
                found = True
                break
        if not found:
            print(f"  section check: missing '{r}'")
            errors += 1

    # 7. H1 count
    h1_count = len([l for l in lines if l.startswith('# ')])
    if h1_count != 1:
        print(f"  toc check: document should have exactly 1 H1 title, found {h1_count}")
        errors += 1

    # 8. Emoji position in ## headings (must be AFTER Chinese number)
    for line in lines:
        if line.startswith('## '):
            after_marker = line[4:].strip()
            first_char = after_marker[0] if after_marker else ''
            import unicodedata
            cat = unicodedata.category(first_char) if first_char else ''
            if cat.startswith('S') and len(after_marker) > 1:
                rest = after_marker[1:].strip()
                if rest:
                    print(f"  toc check: emoji at BEGINNING ({first_char}) instead of after number: {line[:50]}")
                    errors += 1

    # 9. Heading numbering continuity
    chinese_nums = {'一':1, '二':2, '三':3, '四':4, '五':5,
                    '六':6, '七':7, '八':8, '九':9, '十':10}
    rev_nums = {v:k for k,v in chinese_nums.items()}
    h2_numbers = []
    for line in lines:
        if line.startswith('## '):
            after = line[3:].strip()
            num_char = after[0] if after else ''
            if num_char in chinese_nums:
                h2_numbers.append(chinese_nums[num_char])

    if h2_numbers:
        if h2_numbers[0] != 1:
            print(f"  numbering check: section should start from `一`")
            errors += 1
        prev = h2_numbers[0]
        for curr in h2_numbers[1:]:
            if curr <= prev:
                print(f"  numbering check: duplicate or wrong order")
                errors += 1
            prev = curr

    # 10. Blank line before headings
    for i, line in enumerate(lines):
        if line.startswith('## ') and i > 0:
            prev = lines[i-1].strip()
            if prev != '' and not prev.startswith('#'):
                print(f"  toc check: heading not preceded by blank line: {line[:40]}")
                errors += 1

    # 11. H3/H4 must not be numbered
    numbered_heading = re.compile(
        r'^#{3,4}\s+(?:'
        r'(?:[\U0001F000-\U0001FFFF\u2600-\u27BF\u2700-\u27BF]\s*)?'
        r'(?:\d+(?:\.\d+)+|第[一二三四五六七八九十百]+章|[一二三四五六七八九十]+、|[①②③④⑤⑥⑦⑧⑨⑩]|[1-9]️⃣)'
        r')'
    )
    for line in lines:
        if numbered_heading.search(line):
            print(f"  numbering check: numbered H3/H4 is not allowed: {line[:80]}")
            errors += 1

    body_numbering = re.compile(
        r'^\s*(?:'
        r'\d+[.)、]\s+|'
        r'[①②③④⑤⑥⑦⑧⑨⑩]|'
        r'[1-9]️⃣|'
        r'[（(][一二三四五六七八九十]+[）)]|'
        r'第[一二三四五六七八九十百]+[章节条]'
        r')'
    )
    in_code = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith('```'):
            in_code = not in_code
            continue
        if in_code or line.startswith('## ') or line.startswith('|'):
            continue
        if body_numbering.search(line):
            print(f"  numbering check: non-H2 numbering is not allowed: {line[:80]}")
            errors += 1

    # 12. Body emoji density
    import unicodedata as ud
    body_emoji = 0
    body_text_len = 0
    in_code = False
    for line in lines:
        if line.strip().startswith('```'):
            in_code = not in_code
            continue
        if in_code or line.startswith('#') or line.startswith('|') or line.strip().startswith('>'):
            continue
        body_text_len += len(line)
        body_emoji += sum(1 for c in line if ud.category(c).startswith('S'))

    if body_text_len > 500:
        expected = max(2, body_text_len // 300)
        if body_emoji < expected:
            print(f"  emoji density: only {body_emoji} body emoji for {body_text_len} chars, expected ≥ {expected}")
            errors += 1

    # 13. Source URLs
    url_count = content.count('https://')
    if url_count < 3:
        print(f"  source URL check: only {url_count} https:// links found, expected ≥ 3")
        errors += 1
    else:
        print(f"  source URL check: {url_count} links - OK")

    # 14. Minimum size
    if size < 2000:
        print(f"  size check: too small ({size}B)")
        errors += 1

    # 15. Required CTA and insight structure
    insight_count = content.count('> **核心洞察**：')
    if insight_count < 8:
        print(f"  insight check: only {insight_count} core insight blocks found, expected ≥ 8")
        errors += 1

    if '### 🔗 联系该人物' not in content:
        print("  CTA check: missing chapter 6 `### 🔗 联系该人物`")
        errors += 1

    member_cta = '## 🎫 加入家办圈会员'
    if member_cta not in content:
        print("  CTA check: missing final membership CTA")
        errors += 1
    else:
        last_cta_index = content.rfind(member_cta)
        trailing = content[last_cta_index:].strip()
        if trailing.endswith('---'):
            print("  CTA check: final membership CTA must not be followed by `---`")
            errors += 1

    required_h3 = ['### 📖 信息来源汇总表', '### 🎯 适用人群', '### ⚠️ 信息风险与局限']
    for heading in required_h3:
        if heading not in content:
            print(f"  appendix check: missing `{heading}`")
            errors += 1

    print(f"\nResults: {'PASS' if errors == 0 else f'FAIL ({errors} issues)'}")
    sys.exit(0 if errors == 0 else 1)

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python3 validate.py <report.md>")
        sys.exit(1)
    validate(sys.argv[1])
