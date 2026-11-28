"""秀人提取专用消息边界适配；不改动既有 MissAV 解析器。"""
from __future__ import annotations

import json
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path


@dataclass
class Message:
    text: str
    source: dict
    reliable_boundary: bool = True


def visible_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return ''.join(visible_text(part) for part in value)
    if isinstance(value, dict):
        return visible_text(value.get('text', ''))
    return ''


def json_messages(payload, source: str, chat=None):
    """仅访问已知消息容器；不递归扫描回复、转发元数据或任意字符串。"""
    if isinstance(payload, dict):
        if payload.get('ok') is False:
            raise ValueError('输入为失败响应，不能当作消息处理')
        if 'messages' in payload:
            return json_messages(payload['messages'], source, payload.get('id', chat))
        if 'chats' in payload:
            chats = payload['chats']
            if not isinstance(chats, dict) or not isinstance(chats.get('list'), list):
                raise ValueError('无法识别 chats 容器')
            return [m for item in chats['list'] for m in json_messages(item, source)]
        for key in ('items', 'data'):
            if key in payload:
                return json_messages(payload[key], source, chat)
        if any(key in payload for key in ('text', 'caption', 'message')):
            payload = [payload]
        else:
            raise ValueError('没有可识别的消息容器')
    if not isinstance(payload, list):
        raise ValueError('消息容器必须是对象或数组')
    result = []
    for index, row in enumerate(payload, 1):
        if not isinstance(row, dict):
            raise ValueError('每条消息必须是对象；字符串数组没有可靠消息边界')
        if row.get('type') == 'service' or row.get('action'):
            continue
        parts = [visible_text(row.get(key)) for key in ('text', 'caption')]
        if not any(parts):
            parts = [visible_text(row.get('message'))]
        body = '\n'.join(dict.fromkeys(part for part in parts if part))
        result.append(Message(body, {
            'input': source, 'ordinal': index,
            'chat_id': row.get('chat_id', chat),
            'message_id': row.get('message_id', row.get('id')),
        }))
    return result


class TelegramHTML(HTMLParser):
    """只读取每个 .message 的 .text；相册 joined 消息也绝不继承标签。"""
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.source = source
        self.stack = []
        self.current = None
        self.messages = []
        self.saw_message = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set(attrs.get('class', '').split())
        if tag == 'br':
            self.handle_data('\n')
            return
        if tag in {'img', 'meta', 'link', 'hr', 'input', 'wbr', 'source'}:
            return
        if 'message' in classes:
            if self.current is not None:
                raise ValueError('HTML 消息发生嵌套，无法确认边界')
            self.saw_message = True
            self.current = {'depth': len(self.stack), 'parts': [], 'id': attrs.get('id'),
                            'service': 'service' in classes}
        parent = self.stack[-1] if self.stack else {}
        self.stack.append({'tag': tag, 'text': 'text' in classes or parent.get('text', False),
                           'blocked': bool(classes & {'reply_to', 'forwarded', 'signature'})
                           or tag in {'script', 'style'} or parent.get('blocked', False)})

    def handle_startendtag(self, tag, attrs):
        if tag == 'br':
            self.handle_data('\n')

    def handle_data(self, data):
        if self.current and self.stack and self.stack[-1]['text'] and not self.stack[-1]['blocked']:
            self.current['parts'].append(data)

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1]['tag'] != tag:
            if tag in {'br', 'img', 'meta', 'link', 'hr', 'input'}:
                return
            raise ValueError('HTML 标签结构不完整，不能可靠恢复消息边界')
        self.stack.pop()
        if self.current and len(self.stack) == self.current['depth']:
            if not self.current['service']:
                self.messages.append(Message(''.join(self.current['parts']), {
                    'input': self.source, 'ordinal': len(self.messages) + 1,
                    'chat_id': None, 'message_id': self.current['id'],
                }))
            self.current = None


def parse_input(text: str, *, source='paste', format='text', single_message=False, separator=None):
    if single_message and separator:
        raise ValueError('单条消息与分隔符不能同时使用')
    if format in {'json', 'jsonl'}:
        if format == 'json':
            return json_messages(json.loads(text), source)
        result = []
        for line, value in enumerate(text.splitlines(), 1):
            if value.strip():
                result.extend(json_messages(json.loads(value), f'{source}:line{line}'))
        return result
    if format == 'html':
        parser = TelegramHTML(source)
        parser.feed(text)
        parser.close()
        if parser.current or not parser.saw_message:
            raise ValueError('没有完整的 Telegram HTML 消息边界')
        return parser.messages
    if separator is not None:
        if not separator.strip() or '\n' in separator or '\r' in separator:
            raise ValueError('分隔符必须是一行非空文字')
        chunks, current = [], []
        for line in text.splitlines():
            if line == separator:
                chunks.append('\n'.join(current))
                current = []
            else:
                current.append(line)
        chunks.append('\n'.join(current))
        return [Message(chunk, {'input': source, 'ordinal': i})
                for i, chunk in enumerate(chunks, 1) if chunk.strip()]
    return [Message(text, {'input': source, 'ordinal': 1}, reliable_boundary=single_message)]


def load_messages(path: Path, **kwargs):
    formats = {'.json': 'json', '.jsonl': 'jsonl', '.html': 'html', '.htm': 'html'}
    return parse_input(path.read_text(encoding='utf-8-sig'), source=str(path.resolve()),
                       format=formats.get(path.suffix.lower(), 'text'), **kwargs)
