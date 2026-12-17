"""Optional browser regression tests. Requires Python Playwright, Node.js and Chromium."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import subprocess,json
import os
base=Path(__file__).resolve().parents[1]; src=(base/'adapters/chromium/convert-field.mjs').read_text().replace('export async function','async function',1)
maps=json.loads(subprocess.check_output(['node','--input-type=module','-e',f'import {{layouts}} from "{base}/adapters/chromium/layouts.mjs"; console.log(JSON.stringify(layouts))']))
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'),args=['--no-sandbox']); page=b.new_page()
 def run(direction='en_to_ru',delay=0): return page.evaluate('async ([src,map,delay])=>await eval("("+src+")")(map,delay)',[src,maps[direction],delay])
 def select(): page.locator('#e').focus(); page.evaluate('''() => {let e=document.querySelector('#e');if(e.setSelectionRange){e.setSelectionRange(0,e.value.length);return;}let r=document.createRange(); r.selectNodeContents(e); let s=getSelection();s.removeAllRanges();s.addRange(r)}''')
 n=0
 for html,expected in [('ghbdtn','привет'),('<p>ghbdtn</p><p><br></p><p>vbh</p>','<p>привет</p><p><br></p><p>мир</p>'),('<p><b>ghb</b>dtn 😊</p><p>vbh</p>','<p><b>при</b>вет 😊</p><p>мир</p>')]:
  page.set_content(f'<div id="e" contenteditable="true">{html}</div>'); select(); assert run()=='verified-dom'; assert page.locator('#e').inner_html()==expected; n+=1; select(); assert run('ru_to_en')=='verified-dom'; assert page.locator('#e').inner_html()==html; n+=1
 for attrs,html in [('contenteditable="true"','ghbdtn<span contenteditable="false">LOCKED</span>'),('contenteditable="true" aria-readonly="true"','ghbdtn')]:
  page.set_content(f'<div id="e" {attrs}>{html}</div>'); select(); assert run()=='unsupported'; assert page.locator('#e').inner_html()==html; n+=1
 for field in ['<input id="e" value="ghbdtn">','<textarea id="e">ghbdtn</textarea>']:
  page.set_content(field); select(); assert run()=='verified-dom'; assert page.locator('#e').input_value()=='привет'; n+=1
 page.set_content('<div id="e" contenteditable="true">ghbdtn</div><input id="other">'); select(); page.evaluate('setTimeout(()=>document.querySelector("#other").focus(),10)'); assert run(delay=100)=='changed'; assert page.locator('#e').inner_text()=='ghbdtn'; n+=1
 # Simulate a ProseMirror placeholder decoration disappearing after input.
 page.set_content('<div id="e" class="ProseMirror ProseMirror-focused" contenteditable="true"><p class="placeholder" data-placeholder="Test">ghbdtn</p></div>'); select()
 page.evaluate("document.querySelector('#e').addEventListener('input',()=>{let p=document.querySelector('#e p');p.removeAttribute('class');p.removeAttribute('data-placeholder')})")
 assert run()=='verified-dom'; assert page.locator('#e').inner_text()=='привет'; n+=1
 # Real formatting changes must still stop the conversion.
 page.set_content('<div id="e" class="ProseMirror" contenteditable="true"><p>ghbdtn</p></div>'); select()
 page.evaluate("document.querySelector('#e').addEventListener('input',()=>{document.querySelector('#e p').style.fontWeight='bold'})")
 assert run()=='unverified:structure-style'; n+=1
 # Ordinary editors remain strict, even for placeholder attributes.
 page.set_content('<div id="e" contenteditable="true"><p class="placeholder">ghbdtn</p></div>'); select()
 page.evaluate("document.querySelector('#e').addEventListener('input',()=>document.querySelector('#e p').removeAttribute('class'))")
 assert run()=='unverified:structure-class'; n+=1
 # Unknown classes in ProseMirror remain strict.
 page.set_content('<div id="e" class="ProseMirror" contenteditable="true"><p>ghbdtn</p></div>'); select()
 page.evaluate("document.querySelector('#e').addEventListener('input',()=>document.querySelector('#e p').classList.add('bold'))")
 assert run()=='unverified:structure-class'; n+=1
 # Unknown data attributes are still rejected, with names and change kinds only.
 page.set_content('<div id="e" class="ProseMirror" contenteditable="true"><p data-state="private-old-value">ghbdtn</p></div>'); select()
 page.evaluate("document.querySelector('#e').addEventListener('input',()=>{let p=document.querySelector('#e p');p.setAttribute('data-state','private-new-value');p.setAttribute('data-test','private-added-value')})")
 result=run(); assert result=='unverified:structure-data[p.data-state.changed;p.data-test.added]',result
 assert page.locator('#e').inner_text()=='пhbdtn'; n+=1
 page.set_content('<div id="e" class="ProseMirror" contenteditable="true" data-test="private-value"><p>ghbdtn</p></div>'); select()
 page.evaluate("document.querySelector('#e').addEventListener('input',()=>document.querySelector('#e').removeAttribute('data-test'))")
 assert run()=='unverified:structure-data[div.data-test.removed]'; n+=1
 # Root selection-state metadata may disappear, reappear or change during editing.
 for mutation in ["e.removeAttribute('data-has-range')", "e.setAttribute('data-has-range','false')", "e.toggleAttribute('data-has-range')"]:
  page.set_content('<div id="e" class="ProseMirror" contenteditable="true" data-has-range="true"><p><b>ghb</b>dtn 😊</p><p><br></p><p>vbh</p></div>'); select()
  page.evaluate("document.querySelector('#e').addEventListener('input',()=>{let e=document.querySelector('#e');"+mutation+"})")
  assert run()=='verified-dom'; assert page.locator('#e').inner_html()=='<p><b>при</b>вет 😊</p><p><br></p><p>мир</p>'; n+=1
  select(); assert run('ru_to_en')=='verified-dom'; assert page.locator('#e').inner_html()=='<p><b>ghb</b>dtn 😊</p><p><br></p><p>vbh</p>'; n+=1
 # Do not ignore the same attribute on descendants or on unrelated editors.
 for html,selector,diagnostic in [('<div id="e" contenteditable="true" data-has-range="true">ghbdtn</div>','#e','div'),('<div id="e" class="ProseMirror" contenteditable="true"><p data-has-range="true">ghbdtn</p></div>','#e p','p')]:
  page.set_content(html); select()
  page.evaluate("document.querySelector('#e').addEventListener('input',()=>document.querySelector('"+selector+"').removeAttribute('data-has-range'))")
  assert run()=='unverified:structure-data['+diagnostic+'.data-has-range.removed]'; n+=1
 # The exception must not hide a simultaneous text or formatting mutation.
 page.set_content('<div id="e" class="ProseMirror" contenteditable="true" data-has-range="true"><p>ghbdtn</p></div>'); select()
 page.evaluate("document.querySelector('#e').addEventListener('input',()=>{let e=document.querySelector('#e');e.removeAttribute('data-has-range');e.querySelector('p').style.fontWeight='bold'})")
 assert run()=='unverified:structure-style'; n+=1
 print(f'{n} real Chromium cases passed'); b.close()
