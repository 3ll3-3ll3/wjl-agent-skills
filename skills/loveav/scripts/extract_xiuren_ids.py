"""从有可靠消息边界的本地输入提取秀人编号；无联网或收藏操作。"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

from xiuren_message_input import Message, load_messages, parse_input

SCHEMA = 'loveav.xiuren-identifiers.v1'
TAGS = {'秀人', '秀人网', 'xiuren', 'xiuren秀人', 'xiuren秀人网',
        '秀人xiuren', '秀人网xiuren'}
TAG_RE = re.compile(r'(?<![\w/#])#([\w]+)', re.UNICODE)
URL_RE = re.compile(r'(?i)(?:[a-z][a-z0-9+.-]*://|www\.|(?:t\.me|[a-z0-9-]+\.(?:com|net|org|cn))/)\S+')
TOKEN = r'[A-Za-z]*\d+(?:[A-Za-z]+)?'
NUMBER_LIST = rf'{TOKEN}(?:\s*[-~～—–至到]\s*{TOKEN}|(?:\s*[,，、/&+]\s*{TOKEN})*)'
MARKER_RE = re.compile(
    rf'(?<![A-Za-z])(?P<marker>No\.?|Vol\.?|编号|期号|第)\s*[:：#.]?\s*'
    rf'(?P<values>{NUMBER_LIST})(?P<suffix>\s*[期集])?', re.I)
BRAND_RE = re.compile(rf'(?<![\w#])(?P<marker>XIUREN(?:秀人网?)?|秀人网?)'
                      rf'\s*[:：#-]?\s*(?P<values>{NUMBER_LIST})', re.I)
DIGITS_RE = re.compile(r'(?<![\w])\d+(?![\w])')
NOISE_RE = [
    re.compile(r'(?<!\d)\d{2,4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?(?!\d)'),
    re.compile(r'(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?!\d)'),
    re.compile(r'(?<!\w)\d+(?:\+\d+)*(?:[.,]\d+)?\s*(?:[KMGT]?B|GB|MB|[PVGM]|张|图|套|部|个|元|块|美元|人|次|分钟|小时|年|月|日|折)(?![A-Za-z])', re.I),
    re.compile(r'[¥￥$€]\s*\d+(?:\.\d+)?'),
    re.compile(r'(?<!\d)[+-]?\d+\.\d+(?!\d)'),
    re.compile(r'(?<![\w])[-+]\d+(?!\w)'),
]


def mask(text, pattern):
    return pattern.sub(lambda m: ' ' * len(m.group()), text)


def extract(messages: list[Message]):
    accepted, reviews, counts = {}, [], Counter()
    for message in messages:
        counts['messages'] += 1
        text = unicodedata.normalize('NFKC', message.text)
        text = mask(text, URL_RE)
        tags = [m.group(1) for m in TAG_RE.finditer(text)]
        related = list(dict.fromkeys(t for t in tags if t.casefold() in TAGS))
        unknown = [t for t in tags if ('秀人' in t or 'xiuren' in t.casefold()) and t not in related]
        source = {**message.source, 'tags': related}
        if not message.reliable_boundary:
            if text.strip():
                reviews.append({'candidate': None, 'reason': '消息边界不可靠；请逐条粘贴或提供显式分隔符', 'source': source})
            continue
        if not related:
            counts['without_tag'] += 1
            if unknown:
                reviews.append({'candidate': None, 'reason': '未识别的相关标签，需确认其确实表示秀人网',
                                'tags': unknown, 'source': source})
            continue
        counts['tagged_messages'] += 1
        series = bool(re.search(r'内购|私购|定制|订制', text))
        text = mask(text, TAG_RE)
        # 字段后半行不作编号依据；保留字段之前独立、明确的作品编号。
        text = mask(text, re.compile(r'(?im)(?:密钥|密码|提取码|售价|价格|下载口令)[^\n]*'))
        noise_spans = [m.span() for pattern in NOISE_RE for m in pattern.finditer(text)]
        covered = []
        seen_review = set()

        def review(candidate, reason, evidence=None):
            key = (candidate, reason)
            if key not in seen_review:
                seen_review.add(key)
                item = {'candidate': candidate, 'reason': reason, 'source': source}
                if evidence:
                    item['evidence'] = evidence[:100]
                reviews.append(item)

        matches = sorted([*MARKER_RE.finditer(text), *BRAND_RE.finditer(text)], key=lambda m: m.start())
        for match in matches:
            start, end = match.span('values')
            if any(start < b and end > a for a, b in covered):
                continue
            covered.append((start, end))
            raw = match.group('values')
            evidence = match.group('marker') + ' ' + raw
            if re.fullmatch(r'\d{1,3}(?:,\d{3})+', raw):
                review(raw, '逗号可能是千位分隔符，也可能是多个编号', evidence)
                continue
            tail = re.match(r'\s*[-~～—–至到,，、/&+]\s*[A-Za-z]*\d+', text[end:])
            if tail:
                # 不把尚未支持的复合区间前半段冒充完整、明确的编号。
                covered.append((end, end + tail.end()))
                review(raw + tail.group(), '复合区间或数字列表格式不明确', evidence)
                continue
            if match.group('marker') == '第' and not match.groupdict().get('suffix'):
                review(raw, '第 N 缺少期/集标记', evidence)
                continue
            if re.search('[A-Za-z]', raw):
                review(raw, '带字母的系列编号，不能去掉字母当作秀人数字编号', evidence)
                continue
            # 区间首端前的负号被区间语法覆盖；其它噪音与命中重叠时不接收。
            if any(start < b and end > a for a, b in noise_spans
                   if not (a > start and text[a:a+1] == '-' and text[a-1:a].isdigit())):
                counts['noise_excluded'] += 1
                continue
            suffix_end = match.end() if match.groupdict().get('suffix') else end
            if suffix_end < len(text) and re.match(r'[\w.:%]', text[suffix_end]):
                review(raw, '数字与其它字段或未支持格式相连', evidence)
                continue
            parts = [int(n) for n in re.findall(r'\d+', raw)]
            if not all(1 <= n <= 15000 for n in parts):
                review(raw, '编号越界：必须为 1–15000', evidence)
                continue
            if re.search(r'[-~～—–至到]', raw):
                if len(parts) != 2 or parts[0] > parts[1]:
                    review(raw, '区间格式或升序不明确', evidence)
                    continue
                parts = list(range(parts[0], parts[1] + 1))
            if series:
                review(raw, '含内购/定制系列标记，不能确认是秀人网正式编号', evidence)
                continue
            for value in parts:
                provenance = {**source, 'evidence': evidence[:100]}
                entry = accepted.setdefault(str(value), [])
                if provenance not in entry:
                    entry.append(provenance)
        remaining = list(text)
        for a, b in covered + noise_spans:
            remaining[a:b] = ' ' * (b - a)
        for match in DIGITS_RE.finditer(''.join(remaining)):
            value = int(match.group())
            if 1 <= value <= 15000:
                if not any(all(s.get(k) == source.get(k) for k in source) for s in accepted.get(str(value), [])):
                    review(match.group(), '有相关标签但数字缺少明确编号标记')
            else:
                counts['unmarked_out_of_range'] += 1
    return {'schema': SCHEMA, 'ids': list(accepted),
            'provenance': [{'id': key, 'sources': value} for key, value in accepted.items()],
            'review': reviews, 'counts': dict(counts)}


def main(argv=None):
    parser = argparse.ArgumentParser(description='本地秀人编号提取，不联网、不收藏')
    parser.add_argument('inputs', nargs='*', type=Path)
    parser.add_argument('--stdin', action='store_true', help='读取粘贴文本的标准输入')
    parser.add_argument('--single-message', action='store_true', help='用户确认每个文本输入恰好是一条消息')
    parser.add_argument('--message-separator', help='用户确认的独占一行消息分隔符')
    parser.add_argument('--output-dir', type=Path, help='指定新的批次目录；不会覆盖已有结果')
    args = parser.parse_args(argv)
    if not args.inputs and not args.stdin:
        parser.error('请指定导出文件或 --stdin')
    try:
        options = {'single_message': args.single_message, 'separator': args.message_separator}
        messages = [m for path in args.inputs for m in load_messages(path, **options)]
        if args.stdin:
            messages.extend(parse_input(sys.stdin.read(), **options))
        result = extract(messages)
        numbers = ''.join(f'{value}\n' for value in result['ids'])
        if args.output_dir:
            folder = args.output_dir.resolve()
            if folder.exists():
                raise ValueError('输出目录已存在；请使用新的批次目录，避免覆盖文件')
            folder.mkdir(parents=True)
            (folder / 'xiuren-ids.txt').write_text(numbers, encoding='utf-8')
            (folder / 'xiuren-review.json').write_text(json.dumps(result['review'], ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            report = {k: v for k, v in result.items() if k != 'review'}
            report['review_count'] = len(result['review'])
            report['created_at'] = datetime.now().astimezone().isoformat()
            (folder / 'xiuren-provenance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(f'结果目录：{folder}', file=sys.stderr)
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        print(f'正式编号 {len(result["ids"])}；待核对 {len(result["review"])}', file=sys.stderr)
        return 0
    except (ValueError, OSError) as exc:
        print(f'提取失败：{exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
