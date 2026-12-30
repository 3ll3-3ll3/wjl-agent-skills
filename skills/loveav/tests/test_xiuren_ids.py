import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from extract_xiuren_ids import extract, main
from xiuren_message_input import Message, parse_input


def run(*texts):
    return extract([Message(text, {'message_id': i, 'input': 'synthetic'})
                    for i, text in enumerate(texts, 1)])


def test_message_isolation_and_no_tag():
    result = run('#秀人 无编号', 'No.5519', '#秀人 No.5520', 'No.5521')
    assert result['ids'] == ['5520']
    assert not result['review']
    assert result['provenance'][0]['sources'][0]['message_id'] == 3


@pytest.mark.parametrize('tag', ['秀人', '秀人网', 'XIUREN', 'xiuren', 'XIUREN秀人网', 'XIUREN秀人', '秀人网XIUREN'])
def test_accepted_tags(tag):
    assert run(f'#{tag} No.5519')['ids'] == ['5519']


@pytest.mark.parametrize('tag', ['非秀人', '秀人网广告', 'notxiuren'])
def test_no_substring_tags(tag):
    result = run(f'#{tag} No.5519')
    assert result['ids'] == []
    assert result['review']


@pytest.mark.parametrize('value', ['No.5519', 'NO：5519', 'Vol. 5519', '第 5519 期', '编号：05519', 'Ｎｏ．５５１９', '秀人网5519'])
def test_formats(value):
    assert run('#秀人 ' + value)['ids'] == ['5519']


def test_multiple_marked_unmarked_and_noise():
    result = run('#秀人 2025.01.24 08:27 121P 1001.58 MB 65+1P ￥99 12元 '
                 'https://example.org/321#秀人 No.5519 Vol.5520 777')
    assert result['ids'] == ['5519', '5520']
    assert [r['candidate'] for r in result['review']] == ['777']


def test_duplicate_order_and_all_sources():
    result = run('#秀人 No.5520 No.5519 No.5520', '#XIUREN No.5519')
    assert result['ids'] == ['5520', '5519']
    assert len(result['provenance'][1]['sources']) == 2


def test_bounds():
    result = run('#秀人 No.1 No.15000 No.0 No.15001')
    assert result['ids'] == ['1', '15000']
    assert [r['candidate'] for r in result['review']] == ['0', '15001']


@pytest.mark.parametrize('text', ['No.5519-5525', 'Vol.5519～5525', '编号5519至5525'])
def test_ranges(text):
    assert run('#秀人 ' + text)['ids'] == [str(n) for n in range(5519, 5526)]


def test_bad_ranges_and_lists():
    assert run('#秀人 No.5525-5519')['ids'] == []
    assert run('#秀人 No.14999-15001')['ids'] == []
    assert run('#秀人 No.5519、5520')['ids'] == ['5519', '5520']


@pytest.mark.parametrize('value', ['No.5519-5525-5530', 'No.5519-5525,5528'])
def test_partial_compound_range_not_accepted(value):
    result = run('#秀人 ' + value)
    assert not result['ids']
    assert result['review']


def test_sample_shaped_date_quantity_and_secret():
    result = run('XIUREN秀人网 2025.01.24 NO.5519 #XIUREN秀人网\n'
                 '[65+1P 968.73 MB]\n资源获取密钥：秀人网5519')
    assert result['ids'] == ['5519']
    assert not result['review']


def test_same_number_can_be_review_and_accepted_in_distinct_messages():
    result = run('#秀人 5519', '#秀人 No.5519')
    assert result['ids'] == ['5519']
    assert result['review'][0]['source']['message_id'] == 1
    assert result['provenance'][0]['sources'][0]['message_id'] == 2


def test_number_before_password_field_is_preserved():
    result = run('#秀人 No.5519 密码: No.5520')
    assert result['ids'] == ['5519']
    assert not result['review']


def test_thousands_separator_is_ambiguous_not_two_ids():
    result = run('#秀人 No.1,500')
    assert not result['ids']
    assert result['review'][0]['candidate'] == '1,500'


def test_inner_purchase_and_alphanumeric_are_not_global_ids():
    result = run('#XIUREN秀人网 #内购无水印 No.048 [121P 1001.58 MB]\n资源获取密钥：系列48',
                 '#秀人网 【XIUREN秀人网】NO：N227')
    assert not result['ids']
    assert [r['candidate'] for r in result['review']] == ['048', 'N227']


@pytest.mark.parametrize('value', ['No.2025.01.24', 'No.12:30', 'No.99元', 'No.12.5', 'No.-123', 'No.5519P'])
def test_marked_noise_is_not_accepted(value):
    assert not run('#秀人 ' + value)['ids']


def test_url_and_hidden_url_never_supply_tag_or_id():
    assert not run('https://example.org/#秀人 No.5519')['ids']
    messages = parse_input(json.dumps({'messages': [{'id': 1, 'text': [
        {'type': 'text_link', 'text': '查看', 'href': 'https://example.org/#秀人/5519'}, ' No.5520']
    }]}), format='json')
    assert not extract(messages)['ids']


def test_json_desktop_and_tgctl_boundaries():
    for key in ('messages', 'items'):
        rows = [{'id': 1, 'text': ['#秀人 ', {'type': 'bold', 'text': 'No.5519'}]},
                {'id': 2, 'text': 'No.5520'}, {'id': 3, 'caption': '#秀人 Vol.5521'}]
        payload = {key: rows} if key == 'messages' else {'data': {key: rows}, 'ok': True}
        result = extract(parse_input(json.dumps(payload), format='json'))
        assert result['ids'] == ['5519', '5521']
    all_chats = {'chats': {'list': [{'id': 99, 'messages': [{'id': 7, 'text': '#秀人 No.5519'}]}]}}
    message = parse_input(json.dumps(all_chats), format='json')[0]
    assert message.source['chat_id'] == 99
    assert message.source['message_id'] == 7


def test_jsonl_and_service():
    text = '\n'.join(json.dumps(row) for row in [
        {'id': 1, 'text': '#秀人 No.5519'}, {'id': 2, 'text': 'No.5520'},
        {'id': 3, 'type': 'service', 'text': '#秀人 No.5521'}])
    assert extract(parse_input(text, format='jsonl'))['ids'] == ['5519']


def test_html_no_album_tag_inheritance_or_reply_tag():
    html = '''<html><body>
    <div class="message default" id="message1"><div class="body">
    <div class="text">#秀人 <b>No.5519</b></div></div></div>
    <div class="message default joined" id="message2"><div class="text">No.5520</div></div>
    <div class="message default" id="message3"><div class="reply_to">#秀人</div>
    <div class="text">No.5521 <a href="https://example.org/#秀人">跳转</a></div></div>
    </body></html>'''
    result = extract(parse_input(html, format='html'))
    assert result['ids'] == ['5519']
    assert result['provenance'][0]['sources'][0]['message_id'] == 'message1'


def test_unknown_plaintext_boundary_requires_explicit_choice():
    text = '#秀人\n\nNo.5519'
    result = extract(parse_input(text))
    assert not result['ids']
    assert len(result['review']) == 1
    assert extract(parse_input(text, single_message=True))['ids'] == ['5519']
    result = extract(parse_input('#秀人\n---MSG---\nNo.5519', separator='---MSG---'))
    assert not result['ids']


@pytest.mark.parametrize('text,format', [('not json', 'json'), ('{"ok":false}', 'json'),
                                         ('["#秀人", "No.5519"]', 'json'),
                                         ('<div>#秀人 No.5519</div>', 'html'),
                                         ('<div class="message"><div class="text">#秀人 No.5519', 'html')])
def test_invalid_inputs_do_not_fall_back_to_one_message(text, format):
    with pytest.raises(ValueError):
        parse_input(text, format=format)


def test_output_minimal_provenance_and_no_overwrite(tmp_path):
    input_path = tmp_path / 'input.json'
    input_path.write_text(json.dumps({'messages': [{'id': 42, 'text': '#秀人 No.5519 unrelated-private-chat'}]}), encoding='utf-8')
    folder = tmp_path / 'result'
    assert main([str(input_path), '--output-dir', str(folder)]) == 0
    assert (folder / 'xiuren-ids.txt').read_text() == '5519\n'
    assert 'unrelated-private-chat' not in (folder / 'xiuren-provenance.json').read_text()
    assert main([str(input_path), '--output-dir', str(folder)]) == 2
