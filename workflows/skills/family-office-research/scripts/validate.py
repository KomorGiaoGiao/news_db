#!/usr/bin/env python3
"""Report validation script. Run before publishing."""
import re, sys, os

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
    if 'keywords' in first10.lower() or '\u5173\u952e\u8bcd' in first10:
        print("  keyword check: keywords found in first 10 lines")
    else:
        print("  keyword check: NOT found in first 10 lines")
        errors += 1

    # 2. emoji check on ## headings
    for line in lines:
        if line.startswith('## '):
            h = line[3:].strip()
            # simple emoji detection: any non-ASCII char outside normal ranges
            has_emoji = bool(re.search(r'[\U0001F000-\U0001FFFF\u2600-\u27BF\u2700-\u27BF]', h))
            if not has_emoji and '\u6838\u5fc3\u4fe1\u606f\u5361' not in h:
                print(f"  emoji check: heading missing emoji: {h[:40]}")
                errors += 1

    # 3. Mermaid block check
    mermaid = content.count('mermaid')
    if mermaid > 0:
        backticks = content.count('```')
        print(f"  mermaid check: {mermaid} mermaid blocks, backtick pairs: {backticks}")
        if backticks % 2 != 0:
            print(f"  mermaid check: unbalanced backticks ({backticks})")
            errors += 1

    # 4. Placeholder text
    if '{{' in content:
        c = content.count('{{')
        print(f"  placeholder check: {c} placeholder(s) found")
        errors += 1
    else:
        print("  placeholder check: none found")

    # 5. Source citations
    src_count = content.count('\u6765\u6e90')  # 来源
    print(f"  source citations: {src_count}")
    if src_count < 2:
        errors += 1

    # 6. Required sections
    required = ['核心信息卡', '家族背景', '创始人', '代际传承', '核心团队', '投资哲学', '资产配置', '对亚洲', '信息来源']
    # Check 家办/家族办公室 separately due to variable naming
    found_fo = any(line.startswith('## ') and ('家办' in line or '家族办公室' in line) for line in lines)
    if not found_fo:
        print(f"  section check: missing '家办/家族办公室'")
        errors += 1
    for r in required:
        found = False
        for line in lines:
            if line.startswith('## ') and r in line:
                found = True
                break
        if not found:
            print(f"  section check: missing '{r}'")
            errors += 1


    # 8. Feishu TOC compatibility
    h1_count = len([l for l in lines if l.startswith('# ')])
    if h1_count != 1:
        print(f"  toc check: document should have exactly 1 H1 title, found {h1_count}")
        errors += 1

    # Check emoji position: should be at END of ## headings, not beginning
    for line in lines:
        if line.startswith('## '):
            after_marker = line[4:].strip()
            import unicodedata
            first_char = after_marker[0] if after_marker else ''
            if first_char:
                cat = unicodedata.category(first_char)
                # Only flag Symbol category (So=Other Symbol, Sm=Math, Sc=Currency, Sk=Modifier)
                # This catches emoji like 💎 but NOT Chinese characters (Lo=Other Letter)
                if cat.startswith('S') and len(after_marker) > 1:
                    rest = after_marker[1:].strip()
                    if rest:
                        print(f"  toc check: emoji at BEGINNING ({first_char}) interferes with Feishu TOC: {line[:50]}")
                        print(f"            put emoji AFTER Chinese number, like: `## 一、{first_char}{rest}`")
                        errors += 1

    # Check heading hierarchy (no jumping levels)
    found_h2 = False
    for line in lines:
        if line.startswith('## ') and not line.startswith('### ') and not line.startswith('# '):
            found_h2 = True
        if line.startswith('#### '):
            if not found_h2:
                print(f"  toc check: H4 without preceding H2: {line[:40]}")
                errors += 1

    # Check headings have blank line before them (Feishu parser requirement)
    # 8.5. Check heading numbering continuity (一→二→三, no gaps)
    chinese_nums = {'一':1, '二':2, '三':3, '四':4, '五':5,
                    '六':6, '七':7, '八':8, '九':9, '十':10}
    rev_nums = {v:k for k,v in chinese_nums.items()}
    h2_numbers = []
    for line in lines:
        if line.startswith('## '):
            after = line[3:].strip()
            # Extract the first Chinese number char
            import unicodedata as ud
            num_char = after[0] if after else ''
            if num_char in chinese_nums:
                h2_numbers.append((chinese_nums[num_char], after[:20]))

    if h2_numbers:
        # Check starts from 一
        if h2_numbers[0][0] != 1:
            print(f"  numbering check: section should start from `一` but found `{h2_numbers[0][1]}`")
            errors += 1
        # Check no gaps and no duplicates
        prev = h2_numbers[0][0]
        for i in range(1, len(h2_numbers)):
            curr = h2_numbers[i][0]
            expected = prev + 1
            if curr == prev:
                print(f"  numbering check: duplicate number `{rev_nums.get(curr, curr)}` -> `{h2_numbers[i][1]}`")
                errors += 1
            elif curr > expected:
                missing = [rev_nums.get(n, str(n)) for n in range(expected, curr)]
                print(f"  numbering check: gap between `{h2_numbers[i-1][1]}` and `{h2_numbers[i][1]}`")
                print(f"               missing: {' → '.join(missing)}")
                errors += 1
            prev = curr

        # Check subsections (###) don't reference wrong chapter number
        if len(h2_numbers) >= 2:
            for i, line in enumerate(lines):
                if line.startswith('### ') or line.startswith('#### '):
                    after = line[4:].strip() if line.startswith('### ') else line[5:].strip()
                    # Find parent H2 by looking backwards
                    parent_num = None
                    for j in range(i-1, -1, -1):
                        if lines[j].startswith('## '):
                            p_after = lines[j][3:].strip()
                            p_num = p_after[0] if p_after and p_after[0] in chinese_nums else None
                            if p_num:
                                parent_num = p_num
                            break
                    # Check if subheading starts with a different Chinese number
                    sub_num = after[0] if after and after[0] in chinese_nums else None
                    if sub_num and parent_num and sub_num != parent_num:
                        print(f"  numbering check: subheading `{after[:30]}` references `{rev_nums.get(chinese_nums[sub_num], sub_num)}`")
                        print(f"               but parent section is `{rev_nums.get(chinese_nums[parent_num], parent_num)}`")
                        errors += 1

    for i, line in enumerate(lines):
        if line.startswith('## ') and i > 0:
            prev = lines[i-1].strip()
            if prev != '' and not prev.startswith('#'):
                print(f"  toc check: heading not preceded by blank line: {line[:40]}")
                errors += 1

    # 9. Body emoji density
    import unicodedata as ud
    # Count emoji in body (non-heading, non-code-block content)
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
    # Expected: at least 1 emoji per ~300 chars of body text
    if body_text_len > 500:  # only check if there's substantial text
        expected = max(2, body_text_len // 300)
        if body_emoji < expected:
            print(f"  emoji density: only {body_emoji} body emoji for {body_text_len} chars")
            print(f"               expected at least {expected} (1 per ~300 chars)")
            errors += 1
        else:
            print(f"  emoji density: {body_emoji} body emoji - OK")

    # 10. Source URL check
    if '来源' in content:
        url_count = content.count('http://') + content.count('https://') + content.count('www.')
        # Also count domain patterns like en.wikipedia.org
        import re as urlre
        domain_pattern = urlre.findall(r'[a-z]+\.[a-z]+\.[a-z]{2,4}', content)
        url_count += len(domain_pattern)
        if url_count < 3:
            print(f"  source URL check: only {url_count} links found, expected at least 3")
            errors += 1
        else:
            print(f"  source URL check: {url_count} links - OK")

    # 7. Minimum size
    if size < 2000:
        print(f"  size check: too small ({size}B)")
        errors += 1

    print(f"\nResults: {'PASS' if errors == 0 else f'FAIL ({errors} issues)'}")
    sys.exit(0 if errors == 0 else 1)

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python3 validate.py <report.md>")
        sys.exit(1)
    validate(sys.argv[1])
