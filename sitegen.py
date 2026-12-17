"""Build the free podcast site from its public audio editions. Standard library only."""
import datetime as dt
from email.utils import format_datetime
from html import escape
from pathlib import Path
import hashlib
import os
import json
import re
import shutil
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / '_site'
URL = 'https://liltruth.github.io/eight-before-work-podcast/'
NAME = 'Eight Before Work'
FEED = URL+'feed.xml'
TAGLINE = 'What’s hot on X today? Eight stories in fifteen minutes.'
NOTICE = 'This show uses AI-generated narration.'
ABOUT = (NOTICE+' Each morning we check eight conversations on X against '
         'the reporting, data and documents behind them. AI, cybersecurity, science and math, with a '
         'chime for each new story. Grok assists with research.')
TRAILER = dict(title='Fifteen runners and a laptop',date='2026-12-17T16:41:00+02:00', duration=83,
               chapters=[], kind='trailer',file='trailer.m4a',
               intro='How close could a laptop get to guessing fifteen runners’ oxygen readings? We checked a sports study’s spreadsheet against Blacklight’s formula, then changed one number.',
               links=[['The study','https://doi.org/10.1371/journal.pone.0344573'],
                      ['Public data','https://doi.org/10.5281/zenodo.17702665'],
                      ['Blacklight’s findings','https://blacklight.science/posts/papers-report-rng-data/']])
NS = 'http://www.itunes.com/dtds/podcast-1.0.dtd'
ET.register_namespace('itunes',NS)
ET.register_namespace('atom','http://www.w3.org/2005/Atom')

def add(parent,key,val=None,**attributes):
    key=key.replace('itunes:', '{'+NS+'}')
    element=ET.SubElement(parent,key,attributes)
    if val is not None:
        element.text=str(val)
    return element

def clock(seconds):
    return f'{seconds//60:02d}:{seconds%60:02d}'

def full(day,folder):
    meta=json.loads((folder/'episode.json').read_text())
    assert dt.date.fromisoformat(day).isoformat()==day and meta['date'][:10]==day
    assert meta['kind']=='full' and meta['file']==day+'.m4a'
    assert meta['duration']==900 and len(meta['chapters'])==8
    assert [v[0] for v in meta['chapters']]==sorted(set(v[0] for v in meta['chapters']))
    assert meta['chapters'][0][0]==0 and meta['chapters'][-1][0]<900
    for label,link in meta['links']:
        assert re.fullmatch(r'https://[^<>\s"]+',link)
    data=folder/meta['file']
    assert data.stat().st_size in range(3000000,20000000)
    assert hashlib.sha256(data.read_bytes()).hexdigest()==meta['sha256']
    return meta

def feed(episodes):
    rss=ET.Element('rss',version='2.0')
    ch=add(rss,'channel')
    add(ch,'title',NAME)
    add(ch,'link',URL)
    add(ch,'{http://www.w3.org/2005/Atom}link',href=FEED,rel='self',type='application/rss+xml')
    add(ch,'description',TAGLINE+' '+ABOUT)
    add(ch,'language','en')
    add(ch,'itunes:author',NAME)
    add(ch,'itunes:explicit','false')
    add(ch,'itunes:type','episodic')
    add(ch,'itunes:image',href=URL+'cover.png')
    add(add(ch,'itunes:category',text='News'),'itunes:category',text='Tech News')
    add(ch,'itunes:category',text='Science')
    for m in episodes:
        item=add(ch,'item')
        audio=PUBLIC/m['file']
        add(item,'title',m['title'])
        add(item,'itunes:author',NAME)
        add(item,'itunes:episodeType',m['kind'])
        add(item,'itunes:explicit','false')
        add(item,'link',URL+'#'+audio.stem)
        add(item,'description', '\n'.join([m['intro'],NOTICE,'']+
            [clock(sec)+' '+title for sec,title in m['chapters']]+['']+
            [label+' — '+link for label,link in m['links']]))
        add(item,'pubDate',format_datetime(dt.datetime.fromisoformat(m['date'])))
        add(item,'guid',str(uuid.uuid5(uuid.NAMESPACE_URL,URL+audio.name)),isPermaLink='false')
        add(item,'enclosure',url=URL+audio.name,type='audio/mp4',length=str(audio.stat().st_size))
        add(item,'itunes:duration',m['duration'])
    ET.indent(rss)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n'+ET.tostring(rss,encoding='utf-8')

def player(m,latest):
    chapterbuttons=''.join(f'<button class="jump" data-sec="{sec}"><b>{clock(sec)}</b> {escape(name)}</button>' for sec,name in m['chapters'])
    links=''.join(f'<li><a href="{escape(u)}">{escape(t)}</a></li>' for t,u in m['links'])
    stamp=dt.date.fromisoformat(m['date'][:10]).strftime('%b %d, %Y').upper()
    what='TRAILER' if m['kind']=='trailer' else ('LATEST' if latest else 'EPISODE')
    filename=escape(m['file'])
    return f"""<article id="{filename.split('.')[0]}">
<header>{what} &nbsp; / &nbsp; {stamp} &nbsp; / &nbsp; {clock(m['duration'])}</header>
<h2>{escape(m['title'])}</h2><p>{escape(m['intro'])}</p>
<audio controls preload="{'metadata' if latest or m['kind']=='trailer' else 'none'}" src="{filename}"></audio>
{('<details><summary>Jump to a story</summary>'+chapterbuttons+'</details>') if chapterbuttons else ''}
<details><summary>Sources and links</summary><ul>{links}</ul></details>
<footer><small>{NOTICE}</small><a download href="{filename}">Download audio ↓</a></footer></article>"""

def build(local=None):
    PUBLIC.mkdir(exist_ok=True)
    for filename in ('cover.png','trailer.m4a'):
        shutil.copyfile(ROOT/filename,PUBLIC/filename)
    if local:
        folders=[(json.loads((local/'episode.json').read_text())['date'][:10],local)]
    else:
        output=subprocess.check_output(['gh','release','list','--limit','30','--exclude-drafts','--json','tagName'])
        folders=[]
        for entry in json.loads(output):
            tag=entry['tagName']
            if not re.fullmatch(r'edition-\d{4}-\d{2}-\d{2}',tag):continue
            work = ROOT/'.downloads'/tag
            subprocess.run(['gh','release','download',tag,'--dir',str(work),'--clobber'],check=True)
            folders.append((tag[8:],work))
    episodes=[]
    for day,folder in sorted(folders,reverse=True):
        m=full(day,folder)
        shutil.copyfile(folder/m['file'],PUBLIC/m['file'])
        episodes.append(m)
    episodes.append(TRAILER)
    xml=feed(episodes)
    ET.fromstring(xml)
    (PUBLIC/'feed.xml').write_bytes(xml)
    html=(ROOT/'template.html').read_text().replace('<!-- PLAYERS -->',''.join(player(m,i==0) for i,m in enumerate(episodes)))
    (PUBLIC/'index.html').write_text(html)
    print('Built',len(episodes),'items')

if __name__=='__main__':
    if sys.argv[1:]==['verify']:
        full(os.environ['GITHUB_REF_NAME'].split('/')[1],Path('delivery'))
    else:
        build(Path(sys.argv[1]) if len(sys.argv)>1 else None)
