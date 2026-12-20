"""Optional real Chromium tests for the one-operation HTML field route."""
import os
from pathlib import Path

import pytest

playwright = pytest.importorskip('playwright.sync_api')
ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / 'adapters/chromium/convert-field.mjs').read_text().replace('export async function', 'async function', 1)
MAP = dict(zip("ghbdtnvjrf", "приветмока"))


@pytest.fixture(scope='module')
def browser():
    with playwright.sync_playwright() as p:
        path = os.environ.get('KEYSWITCHER_TEST_CHROMIUM')
        options = {'headless': True}
        if path:
            options['executable_path'] = path
        instance = p.chromium.launch(**options)
        try:
            yield instance
        finally:
            instance.close()


@pytest.fixture
def page(browser):
    page = browser.new_page()
    page.goto('about:blank')
    page.bring_to_front()
    try:
        yield page
    finally:
        page.close()


def run(page, direction=MAP, route_id=None, mode='instant'):
    return page.evaluate('args => { ' + JS + '; return convertActiveField(...args); }', [direction, 150, route_id, mode])


@pytest.mark.parametrize('markup', ['<input type="text">', '<input type="search">', '<input type="url">', '<textarea></textarea>'])
def test_single_operation_and_undo(page, markup):
    page.set_content(markup)
    page.locator('input,textarea').evaluate('el => {el.value="X ghbdtn Y";el.focus();el.setSelectionRange(2,8);window.edits=0;el.addEventListener("input",()=>window.edits++);}')
    assert run(page) == 'verified-dom'
    assert page.locator('input,textarea').input_value() == 'X привет Y'
    assert page.evaluate('window.edits') == 1
    page.keyboard.press('Control+z')
    assert page.locator('input,textarea').input_value() == 'X ghbdtn Y'


def test_multiline_and_emoji(page):
    page.set_content('<textarea></textarea>')
    page.locator('textarea').evaluate('el => {el.value="😀 ghbdtn\\n\\nghbdtn Z";el.focus();el.setSelectionRange(3,17);}')
    assert run(page) == 'verified-dom'
    assert page.locator('textarea').input_value() == '😀 привет\n\nпривет Z'


@pytest.mark.parametrize('markup', ['<input readonly value="ghbdtn">', '<input type="password" value="ghbdtn">', '<input autocomplete="one-time-code" value="ghbdtn">'])
def test_protected_fields(page, markup):
    page.set_content(markup)
    page.locator('input').evaluate('el => {el.focus();el.select();}')
    assert run(page) == 'unsupported'
    assert page.locator('input').input_value() == 'ghbdtn'


def test_guard_revocation_before_write(page):
    page.set_content('<input value="ghbdtn">')
    page.locator('input').evaluate('el => {el.focus();el.select();}')
    page.evaluate('window.chrome = {runtime:{sendMessage:async()=>({allowed:false})}}')
    assert run(page, route_id='a'*32) == 'changed'
    assert page.locator('input').input_value() == 'ghbdtn'


def select_editable(page):
    page.locator('[contenteditable]').evaluate('el => {el.focus(); const r=document.createRange();r.selectNodeContents(el);const s=getSelection();s.removeAllRanges();s.addRange(r);}')


@pytest.mark.parametrize('markup', ['<div contenteditable="true">ghbdtn</div>', '<div contenteditable="true" class="ProseMirror"><p>ghbdtn</p></div>'])
def test_contenteditable_instant(page, markup):
    page.set_content(markup)
    select_editable(page)
    assert run(page) == 'verified-dom'
    assert page.locator('[contenteditable]').text_content() == 'привет'
    page.keyboard.press('Control+z')
    assert page.locator('[contenteditable]').text_content() == 'ghbdtn'


@pytest.mark.parametrize('mode', ['instant', 'animated'])
@pytest.mark.parametrize('markup,expected', [
    ('<b>ghb</b>dtn', '<b>при</b>вет'),
    ('<p>ghbdtn</p><p>ghbdtn</p>', '<p>привет</p><p>привет</p>'),
    ('<p>ghbdtn</p><p><br></p><p>ghbdtn</p>', '<p>привет</p><p><br></p><p>привет</p>'),
    ('ghbdtn<br>ghbdtn', 'привет<br>привет'),
])
def test_cross_node_preserves_structure(page, mode, markup, expected):
    page.set_content('<div contenteditable="true" class="ProseMirror">'+markup+'</div>')
    select_editable(page)
    assert run(page, mode=mode) == 'verified-dom'
    assert page.locator('div').inner_html() == expected


def test_page_can_cancel_instant_edit(page):
    page.set_content('<input value="ghbdtn">')
    page.locator('input').evaluate('el => {el.focus();el.select();el.addEventListener("beforeinput", e => e.preventDefault());}')
    assert run(page) == 'cancelled'
    assert page.locator('input').input_value() == 'ghbdtn'


def test_instant_reverse_and_animated_regression(page):
    page.set_content('<input value="привет">')
    page.locator('input').evaluate('el => {el.focus();el.select();}')
    assert run(page, direction={value: key for key, value in MAP.items()}) == 'verified-dom'
    assert page.locator('input').input_value() == 'ghbdtn'
    assert run(page, mode='animated') == 'verified-dom'
    assert page.locator('input').input_value() == 'привет'


def test_changed_value_after_native_edit_is_not_verified(page):
    page.set_content('<input value="ghbdtn">')
    page.locator('input').evaluate('el => {el.focus();el.select();el.addEventListener("input",()=>{el.value+="!";});}')
    assert run(page) == 'unverified'
    assert page.locator('input').input_value() == 'привет!'


def test_contenteditable_partial_formatted_selection(page):
    page.set_content('<div contenteditable="true"><b>X ghbdtn Y</b><i> other</i></div>')
    page.locator('[contenteditable]').evaluate('el => {el.focus(); const n=el.querySelector("b").firstChild;const r=document.createRange();r.setStart(n,2);r.setEnd(n,8);const s=getSelection();s.removeAllRanges();s.addRange(r);}')
    assert run(page) == 'verified-dom'
    assert page.locator('div').inner_html() == '<b>X привет Y</b><i> other</i>'


def test_contenteditable_guard_revocation(page):
    page.set_content('<div contenteditable="true">ghbdtn</div>')
    select_editable(page)
    page.evaluate('window.chrome = {runtime:{sendMessage:async()=>({allowed:false})}}')
    assert run(page, route_id='a'*32) == 'changed:before-select-guard'
    assert page.locator('div').text_content() == 'ghbdtn'


@pytest.mark.parametrize('mode', ['instant', 'animated'])
def test_textarea_multiline_reverse(page, mode):
    page.set_content('<textarea></textarea>')
    page.locator('textarea').evaluate('el => {el.value="X привет\\n\\nпривет Y";el.focus();el.setSelectionRange(2,16);}')
    assert run(page, direction={value: key for key, value in MAP.items()}, mode=mode) == 'verified-dom'
    assert page.locator('textarea').input_value() == 'X ghbdtn\n\nghbdtn Y'


def test_cross_paragraph_guard_revoked_before_write(page):
    page.set_content('<div contenteditable="true"><p>ghbdtn</p><p><br></p><p>ghbdtn</p></div>')
    select_editable(page)
    page.evaluate('window.chrome = {runtime:{sendMessage:async()=>({allowed:false})}}')
    assert run(page, route_id='a'*32) == 'changed:before-select-guard'
    assert page.locator('div').inner_html() == '<p>ghbdtn</p><p><br></p><p>ghbdtn</p>'


def test_instant_multiline_three_native_edits_both_directions(page):
    page.set_content('<div contenteditable="true" class="ProseMirror"><p>ghbdtn</p><p><br></p><p>vbh</p><p>ghjdthrf</p></div>')
    page.locator('div').evaluate('el => {window.edits=0;el.addEventListener("input",()=>window.edits++);}')
    select_editable(page)
    assert run(page) == 'verified-dom'
    assert page.locator('div').inner_html() == '<p>привет</p><p><br></p><p>мир</p><p>проверка</p>'
    assert page.evaluate('window.edits') == 3
    select_editable(page)
    assert run(page, direction={value: key for key, value in MAP.items()}) == 'verified-dom'
    assert page.locator('div').inner_html() == '<p>ghbdtn</p><p><br></p><p>vbh</p><p>ghjdthrf</p>'
    assert page.evaluate('window.edits') == 6


def test_instant_multiline_guard_revoked_after_first_span(page):
    page.set_content('<div contenteditable="true"><p>ghbdtn</p><p><br></p><p>ghbdtn</p></div>')
    select_editable(page)
    page.evaluate('window.calls=0;window.chrome={runtime:{sendMessage:async()=>({allowed:++window.calls <= 2})}}')
    assert run(page, route_id='a'*32) == 'changed:before-select-guard'
    assert page.locator('div').inner_html() == '<p>привет</p><p><br></p><p>ghbdtn</p>'


def test_selection_changed_between_guard_and_write_is_reported(page):
    page.set_content('<div contenteditable="true"><p>ghbdtn</p><p>ghbdtn</p></div>')
    select_editable(page)
    page.evaluate('''window.calls=0;window.chrome={runtime:{sendMessage:async()=>{
      if(++window.calls === 2) getSelection().collapseToEnd();
      return {allowed:true};}}}''')
    assert run(page, route_id='a'*32) == 'changed:before-write-selection'
    assert page.locator('div').inner_html() == '<p>ghbdtn</p><p>ghbdtn</p>'


def test_last_span_selection_changed_does_not_type_into_caret(page):
    page.set_content('<div contenteditable="true" class="ProseMirror"><p>ghbdtn</p><p><br></p><p>vbh</p><p>ghjdthrf</p></div>')
    select_editable(page)
    page.evaluate('''window.calls=0;window.chrome={runtime:{sendMessage:async()=>{
      if(++window.calls === 6) getSelection().collapseToEnd();
      return {allowed:true};}}}''')
    assert run(page, route_id='a'*32) == 'changed:before-write-selection'
    assert page.locator('div').inner_html() == '<p>привет</p><p><br></p><p>мир</p><p>ghjdthrf</p>'


@pytest.mark.parametrize('markup', ['<input type="text">', '<input type="search">', '<input type="url">', '<textarea></textarea>'])
def test_animated_native_undo_restores_original(page, markup):
    page.set_content(markup)
    field = page.locator('input,textarea')
    field.evaluate('el => {el.value="X ghbdtn Y";el.focus();el.setSelectionRange(2,8);}')
    assert run(page, mode='animated') == 'verified-dom'
    assert field.input_value() == 'X привет Y'
    # Undo grouping belongs to Chromium/the editor. Never consume history
    # beyond the original text to pretend that conversion is one transaction.
    for _ in range(6):
        page.keyboard.press('Control+z')
        if field.input_value() == 'X ghbdtn Y':
            break
    assert field.input_value() == 'X ghbdtn Y'


def test_animated_contenteditable_undo_restores_original(page):
    page.set_content('<div contenteditable="true" class="ProseMirror"><p>ghbdtn</p><p><br></p><p>vbh</p></div>')
    select_editable(page)
    assert run(page, mode='animated') == 'verified-dom'
    field = page.locator('div')
    assert field.inner_html() == '<p>привет</p><p><br></p><p>мир</p>'
    for _ in range(9):
        page.keyboard.press('Control+z')
        if field.inner_html() == '<p>ghbdtn</p><p><br></p><p>vbh</p>':
            break
    assert field.inner_html() == '<p>ghbdtn</p><p><br></p><p>vbh</p>'


def test_animated_cancel_and_no_duplicate_input(page):
    page.set_content('<input value="ghbdtn">')
    field = page.locator('input')
    field.evaluate('el => {el.focus();el.select();window.edits=0;el.addEventListener("input",()=>window.edits++);el.addEventListener("beforeinput",e=>{if(window.edits===1 && e.inputType==="insertReplacementText")e.preventDefault();});}')
    assert run(page, mode='animated') == 'cancelled'
    assert field.input_value() == 'пhbdtn'
    assert page.evaluate('window.edits') == 1
    page.keyboard.press('Control+z')
    assert field.input_value() == 'ghbdtn'


@pytest.mark.parametrize('mode', ['instant', 'animated'])
@pytest.mark.parametrize('reverse', [False, True])
def test_plain_slate_like_editor(mode, reverse, page):
    """DOM-only regression, not Discord's actual React/Slate runtime."""
    initial = ['ghbdtn', 'vbh'] if not reverse else ['привет', 'мир']
    expected = ['привет', 'мир'] if not reverse else ['ghbdtn', 'vbh']
    mapping = dict(zip('ghbdtnvbh', 'приветмир'))
    if reverse:
        mapping = {v:k for k,v in mapping.items()}
    markup = ''.join('<div data-slate-node="element"><span data-slate-node="text"><span data-slate-leaf="true"><span data-slate-string="true">' + word + '</span></span></span></div>' for word in initial)
    page.set_content('<div contenteditable="true" role="textbox" data-slate-editor="true" data-slate-node="value">'+markup+'</div>')
    select_editable(page)
    assert run(page, direction=mapping, mode=mode) == 'verified-dom'
    assert page.locator('[data-slate-string]').all_text_contents() == expected
    assert page.locator('[data-slate-node="element"]').count() == 2
