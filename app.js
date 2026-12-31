import {readTrack, readRangeTrack, readVgm} from './zip.js'
import {aliases} from './aliases.js'

const $ = id => document.getElementById(id)
const root = $('content')
const repo = 'https://github.com/denjhang/Denjhang-VGMRips'
const pageSize = 20
const sections = {games:'Games', systems:'Systems', chips:'Sound chips', composers:'Composers',
  companies:'Companies', authors:'Pack authors'}
const sort = (a,b) => a.localeCompare(b, 'en', {numeric:true, sensitivity:'base'})
const unique = list => [...new Set(list.filter(Boolean))]
const normalize = s => s.normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim()
const fmt = n => n.toLocaleString('en')
const date = s => s ? s.slice(0,10).split('-').reverse().join('.') : ''
const size = n => n >= 1048576 ? (n/1048576).toFixed(2)+' MB' : (n/1024).toFixed(2)+' KB'
const chipName = c => c.replace(' ×2','').replace(/^DMG$/, 'Game Boy DMG')
const credits = s => (s || '').split(/,\s*/).map(s=>s.trim()).filter(s=>s && !/^(various|unknown|not credited)$/i.test(s))
const companies = s => (s || '').replaceAll('\u00a0',' ').split(/,\s*(?!LLC\b|Inc\b|Ltd\b|Co\b)/i)
const trackKey = (a,t) => a.id + '/' + t.sha256
const packUrl = a => '#/pack/' + encodeURIComponent(a.id)
const systemName = a => a.platform + (a.variant === 'Music' ? '' : ' • ' + a.variant)
const displayName = a => a.game + (a.variant !== 'Music' ? ' ('+a.variant+')' :
  a.siblings.length>1 ? ' ('+a.platform+')' : '')
const canPlay = (a,t) => db.audio==='preview' ? !!t.preview :
  db.player && (db.embeddedRoms || a.game!=='SootSound Demo')
const downloadCount = n => fmt(n)+' download'+(n===1?'':'s')
const hash = params => '#/latest?' + new URLSearchParams(Object.entries(params).filter(([,v])=>v))
const group = (key, value) => hash({[key]:value})
const chipText = s => (s.endsWith(' ×2') ? '2x' : '') + chipName(s)
const countLabel = a => a.tracks.length + (/Sound Effects|Voices/.test(a.variant) ? ' tracks' : ' songs')
function duration(samples) {
  const secs = Math.round(samples/44100)
  return Math.floor(secs/60) + ':' + String(secs%60).padStart(2,'0')
}
function el(tag, text, style) {
  const node = document.createElement(tag)
  if (text != null) node.textContent = text
  if (style) node.className = style
  return node
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg')
  const use = document.createElementNS(svg.namespaceURI,'use')
  use.setAttribute('href','#' + name)
  svg.append(use)
  svg.setAttribute('aria-hidden','true')
  return svg
}
function link(label, url, style) {
  const anchor = el('a',label,style)
  anchor.href = url
  if (url.startsWith('https:')) { anchor.target='_blank'; anchor.rel='noopener' }
  return anchor
}
function action(label, fn, symbol, style) {
  const b = el('button',symbol ? '' : label,style)
  b.type = 'button'
  if (symbol) {
    b.title = label
    b.setAttribute('aria-label',label)
    b.append(icon(symbol))
  }
  b.onclick = fn
  return b
}
function getData(name, defaultValue) {
  try { return JSON.parse(localStorage.getItem('vgm.'+name)) ?? defaultValue } catch { return defaultValue }
}
function save(name, value) {
  try { localStorage.setItem('vgm.'+name,JSON.stringify(value)) } catch { /* memory-only in private browsing */ }
}
let db, current, file, playing, generation = 0
const ratings = getData('ratings',{})
const saved = new Set(getData('playlist',[]))
const library = new Map()
function prepare(a) {
  const people = unique(a.tracks.flatMap(t=>credits(t.credit)))
  a.musicians = credits(a.credit)
  if (!a.musicians.length) a.musicians = people
  a.devices = unique(a.tracks.flatMap(t=>t.chips))
  a.groups = {
    games:[a.game], systems:[a.platform], chips:unique(a.devices.map(chipName)),
    composers:unique([...a.musicians,...people]),
    companies:unique([...companies(a.developer),...companies(a.publisher)]),
    authors:credits(a.creator).map(x=>/^denjhang$/i.test(x)?'denjhang':x)
  }
  const otherNames = Object.entries(aliases).filter(([k])=>a.game.includes(k)||a.platform===k).map(([,v])=>v)
  a.search = normalize([a.title,a.game,a.gameJa,a.system,a.platform,a.variant,a.hardware,a.credit,a.creator,
    a.developer,a.publisher,a.id,a.release.tag,...a.groups.chips,...otherNames].join(' '))
  for (const [i,t] of a.tracks.entries()) {
    t.search = normalize([t.title,t.titleJa,t.credit,t.creditJa,...t.chips].join(' '))
    t.number = String(i+1).padStart(a.tracks.length>=100?3:2,'0')
    library.set(trackKey(a,t),[a,t])
  }
}

function bodyImage(a, url = a.images[0]) {
  if (!url) return el('div','No screenshot','empty-art')
  const img = el('img')
  img.src = url
  img.alt = a.game + (url.endsWith('.png')?' screenshot':' cover')
  img.loading = 'lazy'
  return img
}
function addTags(parent, key, values, limit = 999) {
  for (const v of values.slice(0,limit)) parent.append(link(key==='chips'?chipText(v):v,
    group(key,key==='chips'?chipName(v):v),'tag'))
  if (!values.length) parent.append(el('span','Unknown','muted'))
  if (values.length>limit) {
    const more = action('+' + (values.length-limit),()=>{more.remove();addTags(parent,key,values.slice(limit))},null,'tag')
    more.title = 'Show all names'
    parent.append(more)
  }
}
function metadata(a, full = false) {
  const dl = el('dl',null,'metadata')
  function row(label,key,items) {
    const data = el('dd')
    data.dataset.label = label + ':'
    if (key) addTags(data,key,items,full ? 12 : 5)
    else data.textContent = items
    dl.append(el('dt',label + ':'),data)
  }
  row(full ? 'Sound chips':'Chips','chips',a.devices)
  if (full) row('Systems','systems',[a.platform])
  if (full) row('Composers','composers',a.musicians)
  row('Developer','companies',companies(a.developer))
  row('Publisher','companies',companies(a.publisher))
  if (!full) {
    row('Systems','systems',[a.platform])
    row('Composer','composers',a.musicians)
    row('Pack author','authors',a.groups.authors)
  } else row('Release date',null,a.releaseDate || a.date)
  return dl
}
function rating(a) {
  const box = el('div',null,'rating')
  const line = el('div')
  const label = el('small')
  function draw(value) {
    Array.from(line.children).forEach((star,i)=>{
      star.classList.toggle('filled',i<value)
      star.textContent = i<value ? '★':'☆'
    })
    label.textContent = value ? 'Your rating ' + value + '/5' : 'Rate this pack'
  }
  for (let n=1;n<=5;n++) {
    const star = action('★',()=>{
      ratings[a.id] = ratings[a.id]===n ? 0 : n
      save('ratings',ratings)
      draw(ratings[a.id])
    })
    star.title = 'My rating: '+n+'/5 (saved on this device)'
    star.setAttribute('aria-label',star.title)
    star.onmouseenter = ()=>draw(n)
    line.append(star)
  }
  line.onmouseleave = ()=>draw(ratings[a.id])
  draw(ratings[a.id])
  box.append(line,label)
  return box
}
function summary(a) {
  const row = el('article',null,'pack-row')
  const side = el('div',null,'pack-art')
  const cover = link('',packUrl(a),'thumbnail')
  cover.append(bodyImage(a))
  side.append(cover,rating(a))
  const main = el('div',null,'pack-info')
  const title = el('h2',null,'pack-title')
  const name = link(displayName(a),packUrl(a))
  name.prepend(icon('play'))
  const download = link(countLabel(a)+' • '+size(a.release.size),a.release.url,'mini-download')
  download.append(icon('download'))
  download.title = 'Download ZIP • ' + a.release.name
  title.append(name,download)
  const stats = el('small',null,'stats')
  const downloads = a.release.download_count
  if (downloads != null) stats.append(downloadCount(downloads)+' • ')
  stats.append('released ' + date(a.release.published_at) + ' • pack ' + a.version + ' • ',
    link(a.release.tag,repo+'/releases/tag/'+a.release.tag))
  if (a.siblings.length>1) stats.append(' • ',link(a.siblings.length+' versions',group('games',a.game)))
  main.append(title,metadata(a),stats)
  row.append(side,main)
  return row
}

function alphabet(active, to) {
  const letters = el('nav',null,'buttons alphabet')
  letters.setAttribute('aria-label','Filter by title')
  for (const initial of ['All','#',...'ABCDEFGHIJKLMNOPQRSTUVWXYZ']) {
    const a = link(initial,to(initial==='All'?'':initial))
    if (initial===(active||'All')) a.setAttribute('aria-current','true')
    letters.append(a)
  }
  return letters
}
function starts(name, letter) {
  return !letter || (letter==='#' ? !/^[a-z]/i.test(name) : name.toUpperCase().startsWith(letter))
}
function pagination(page,pages,params) {
  const bar = el('div',null,'pagination')
  const buttons = el('nav',null,'buttons')
  buttons.setAttribute('aria-label','Page')
  function add(label,n) {
    const node = n<=0 || n>pages ? el('span',label) : link(label,hash({...params,page:n}))
    if (label===page) node.setAttribute('aria-current','page')
    buttons.append(node)
  }
  add('«',page-1)
  for (let i=1;i<=pages;i++) add(i,i)
  add('»',page+1)
  const select = el('select')
  select.setAttribute('aria-label','Go to page')
  select.add(new Option('Go to page…',''))
  for (let i=1;i<=pages;i++) select.add(new Option('Page '+i,String(i)))
  select.onchange = ()=>{if(select.value) location.hash=hash({...params,page:select.value})}
  bar.append(buttons,select)
  return bar
}
function findTracks(a,q) {
  const terms = normalize(q).split(/\s+/).filter(w=>w && !a.search.includes(w))
  return terms.length ? a.tracks.filter(t=>terms.every(w=>t.search.includes(w))) : a.tracks
}
function directory(key,p) {
  const heading = {chips:'Browse by sound chip',composers:'Browse by composer',games:'Browse by game',
    systems:'Browse by system',companies:'Browse by company',authors:'Browse by pack author'}[key]
  root.append(el('h1',heading))
  const counts = new Map()
  for (const a of db.albums) for (const v of a.groups[key]) counts.set(v,(counts.get(v)||0)+1)
  const entries = [...counts]
  if (entries.length>30) root.append(alphabet(p.letter,letter=>'#/'+key+'?'+new URLSearchParams({letter})))
  const grid = el('div',null,'directory')
  entries.sort(([a,x],[b,y])=>['systems','chips','authors'].includes(key)? y-x || sort(a,b) : sort(a,b))
  for (const [value,count] of entries) {
    if (!starts(value,p.letter)) continue
    const item = link(value,group(key,value))
    item.append(el('b',count))
    grid.append(item)
  }
  root.append(grid.childElementCount?grid:el('p','No entries found.','message'))
}
function listing(p) {
  const heading = p.q ? 'Search results for “'+p.q+'”' : p.games || p.composers || p.systems || p.chips ||
    p.companies || p.authors || 'Recent releases'
  root.append(el('h1',heading))
  const base = {...p,page:null}
  const active = Object.keys(sections).filter(k=>p[k])
  if (p.q || active.length) {
    const filters = el('div',null,'refine')
    for (const key of ['systems','chips']) {
      const choose = el('select')
      choose.setAttribute('aria-label',sections[key])
      choose.add(new Option('All '+sections[key].toLowerCase(),''))
      for (const v of unique(db.albums.flatMap(a=>a.groups[key])).sort(sort)) choose.add(new Option(v,v))
      choose.value = p[key] || ''
      choose.onchange = ()=>{location.hash=hash({...base,[key]:choose.value})}
      filters.append(choose)
    }
    filters.append(link('Clear filters','#/latest'))
    root.append(filters)
  }
  root.append(alphabet(p.letter,letter=>hash({...base,letter})))
  let albums = db.albums.filter(a=>starts(a.game,p.letter) && active.every(k=>a.groups[k].includes(p[k])))
  if (p.q) {
    const exact = p.q.length<=2 && albums.some(a=>normalize(a.game)===normalize(p.q))
    albums = albums.filter(a=>exact ? normalize(a.game)===normalize(p.q) : findTracks(a,p.q).length)
  }
  if (p.letter || p.games || p.q) albums.sort((a,b)=>sort(displayName(a),displayName(b)))
  const pages = Math.ceil(albums.length/pageSize)
  if (!pages) {
    root.append(el('p','No matching packs. Try another search or choose a different letter.','message'),link('View all packs','#/latest'))
    return
  }
  const page = Math.min(pages,Math.max(1,parseInt(p.page,10)||1))
  const start = (page-1)*pageSize, end = Math.min(albums.length,start+pageSize)
  const count = 'Packs '+(start+1)+' to '+end+' of '+albums.length+' total'
  root.append(el('p',count,'result-count'))
  if (pages>1) root.append(pagination(page,pages,base))
  const rows = el('div',null,'rows')
  for (const a of albums.slice(start,end)) {
    const row = summary(a)
    if (p.q) {
      const matches = findTracks(a,p.q)
      if (matches.length<a.tracks.length) {
        const result = link(matches.length+' matching track'+(matches.length===1?'':'s')+' • '+matches[0].title,
          packUrl(a)+'?'+new URLSearchParams({q:p.q}),'matches')
        row.querySelector('.pack-info').append(result)
      }
    }
    rows.append(row)
  }
  root.append(rows)
  if (pages>1) root.append(pagination(page,pages,base),el('p',count))
}

function stop() {
  generation++
  if (playing) {
    playing.controller.abort()
    if (playing.audio) {
      playing.audio.pause()
      const url = playing.audio.src
      if (url.startsWith('blob:')) URL.revokeObjectURL(url)
      playing.audio.removeAttribute('src')
      playing.audio.load()
      playing.audio.remove()
    }
    playing.button.replaceChildren(icon('play'))
    playing.button.closest('tr')?.classList.remove('active')
    playing = null
  }
  transport?.sync(null)
  if (transport) transport.status(null,'20 s preview')
  $('now').hidden = true
}
async function loadSong(a, t, options) {
  if (file) {
    if (/\.zip$/i.test(file.name)) return readTrack(file,t.member,t.sha256,options)
    const bytes = await readVgm(file,t.sha256)
    return options.original ? new Uint8Array(await file.arrayBuffer()) : bytes
  }
  if (db.audio==='zip') return readRangeTrack('./audio/'+a.release.sha256+'.zip',a.release.size,t.member,t.sha256,options)
  if (db.audio==='vgz') {
    const r = await fetch('./audio/'+t.sha256+'.vgz',{mode:'same-origin',redirect:'error',signal:options.signal})
    if (!r.ok) throw new Error('VGZ file not available')
    const blob = await r.blob()
    const bytes = await readVgm(blob,t.sha256)
    return options.original ? new Uint8Array(await blob.arrayBuffer()) : bytes
  }
  throw new Error('Choose a local ZIP, VGM or VGZ for this pack first.')
}
function status(a,t,text) {
  if (transport) return transport.status(t,text)
  const bar = $('now')
  bar.hidden = false
  bar.querySelector('img').src = a.images[0] || './mark.svg'
  bar.querySelector('strong').textContent = a.game + ' • ' + t.title
  bar.querySelector('span').textContent = text
}
async function downloadTrack(a,t,button) {
  button.disabled = true
  try {
    const data = await loadSong(a,t,{original:true})
    const name = t.member.split('/').pop().replace(/\.vg[zm]$/i, data[0]===0x1f ? '.vgz' : '.vgm')
    const url = URL.createObjectURL(new Blob([data],{type:'application/octet-stream'}))
    const anchor = el('a')
    anchor.href = url
    anchor.download = name
    anchor.click()
    setTimeout(()=>URL.revokeObjectURL(url),30000)
  } catch (e) {
    stop()
    status(a,t,e.message)
  } finally { button.disabled = false }
}
async function preview(a,t,button) {
  const same = playing?.track === t
  stop()
  if (same) return
  const id = generation
  const controller = new AbortController()
  const {signal} = controller
  playing = {track:t,controller,button}
  status(a,t,'Checking track…')
  button.replaceChildren(icon('stop'))
  button.closest('tr').classList.add('active')
  try {
    let src, length
    if (db.audio==='preview') {
      src = './previews/'+t.sha256+'.mp3'
      length = Math.min(20*44100,t.samples)
    } else {
      const bytes = await loadSong(a,t,{signal})
      signal.throwIfAborted()
      status(a,t,'Decoding with libvgm…')
      const {renderPreview,previewUrl} = await import('./wasm/player.js')
      const buffer = await renderPreview(bytes,20,signal)
      signal.throwIfAborted()
      src = previewUrl(buffer)
      length = buffer.length
    }
    const audio = new Audio(src)
    playing.audio = audio
    audio.controls = true
    audio.volume = 0.65
    audio.setAttribute('aria-label','Preview controls')
    const bar = $('now').querySelector('.container')
    if(transport) transport.bind(audio)
    else bar.insertBefore(audio,bar.querySelector('button'))
    const text = duration(length)+' preview • '+t.chips.map(chipText).join(' + ')
    status(a,t,text)
    audio.onplaying = ()=>{ if (generation===id) status(a,t,text) }
    audio.onended = ()=>{ if (generation===id) stop() }
    await audio.play().catch(e=>{
      if (e.name !== 'NotAllowedError') throw e
      if (generation===id) status(a,t,'Ready • Press play to listen')
    })
  } catch (e) {
    if (generation!==id) return
    stop()
    status(a,t,e.message)
  }
}
function localFiles() {
  const input = el('input')
  input.type = 'file'
  input.accept = '.zip,.vgz,.vgm'
  input.hidden = true
  const group = el('div',null,'local-files')
  const choose = action('Open local file',()=>input.click(),null,'btn subtle')
  choose.prepend(icon('folder'))
  choose.title = 'Open a matching ZIP, VGM or VGZ in this browser. No uploads.'
  const clear = action('Clear',()=>{ stop(); file=null; input.value=''; show() })
  const label = el('small')
  function show() {
    clear.hidden = !file
    label.textContent = file?.name || (db.audio==='none' ? 'Select the matching ZIP or track to preview it.' : '')
  }
  input.onchange = ()=>{
    if (!input.files[0]) return
    stop()
    file = input.files[0]
    show()
  }
  show()
  group.append(input,choose,label,clear)
  return group
}

function updateCount() {
  $('saved').textContent = saved.size ? String(saved.size) : ''
  save('playlist',[...saved])
}
function tracks(items, inPlaylist=false) {
  const table = el('table',null,'tracks')
  const body = table.createTBody()
  let total=0, loops=0
  for (const [a,t] of items) {
    total += t.samples
    loops += t.loop
    const row = body.insertRow()
    const cell = style=>{ const c=row.insertCell(); c.className=style; return c }
    const play = action('Preview '+t.title,e=>preview(a,t,e.currentTarget),'play','listen')
    play.disabled = !canPlay(a,t)
    if (play.disabled) play.hidden=true
    cell('player').append(play)
    cell('num').textContent = t.number+'.'
    const title = cell('title')
    if (inPlaylist) title.append(link(a.game,packUrl(a),'source'))
    const track = play.disabled ? el('span',t.title) : action(t.title,()=>play.click())
    track.title = [t.titleJa,t.credit,t.creditJa,t.chips.map(chipText).join(' + ')].filter(Boolean).join(' • ')
    title.append(track)
    if (!inPlaylist && t.titleJa && t.titleJa!==t.title) title.append(el('small',t.titleJa,'native-title'))
    const times = el('span',null,'time')
    title.append(times)
    times.append(duration(t.samples))
    if (t.loop) times.append(el('span',' + '+duration(t.loop)))
    const tools = cell('tools')
    if (db.player && db.audio!=='preview') {
      const download = action('Download VGZ • '+t.title,e=>downloadTrack(a,t,e.currentTarget),'download')
      tools.append(download)
    }
    const key = trackKey(a,t)
    const mark = action('',()=>{
      if (saved.has(key)) saved.delete(key)
      else saved.add(key)
      updateCount()
      if (inPlaylist) route()
      else draw()
    })
    function draw() {
      const has = saved.has(key)
      mark.replaceChildren(icon(has?'check':'plus'))
      mark.title = (has?'Remove from playlist':'Add to playlist')+' • '+t.title
      mark.setAttribute('aria-label',mark.title)
      mark.setAttribute('aria-pressed',String(has))
    }
    draw()
    tools.append(mark)
  }
  const sum = table.createTFoot().insertRow()
  const label = sum.insertCell()
  label.colSpan = 2
  label.textContent = 'Total'
  sum.insertCell().textContent = duration(total)+(loops?' + '+duration(loops):'')
  sum.insertCell()
  return table
}

function playlist() {
  root.append(el('h1','My playlist'))
  const list = [...saved].map(key=>library.get(key)).filter(Boolean)
  if (list.length) {
    root.append(el('p',list.length+(list.length===1?' track':' tracks')+' saved on this device.','muted'),tracks(list,true))
    if (db.audio==='none') root.append(el('p','Open the pack to choose your local audio files.'))
  } else {
    root.append(el('p','Use the + button beside a track to save it on this device.','message'),link('Browse packs','#/latest'))
  }
}

let transport
function toolbar(a, entries) {
  let selected = 0, muted = false
  const bar = el('section',null,'transport')
  const top = el('div',null,'transport-top')
  const line = el('strong',entries[0].title)
  const hint = el('small','20 s preview')
  const seek = el('input')
  seek.type='range'
  seek.min = '0'
  seek.max = '1000'
  seek.value = '0'
  seek.setAttribute('aria-label','Seek in preview')
  seek.oninput = ()=>{
    if (playing?.audio?.duration) playing.audio.currentTime = playing.audio.duration * seek.value/1000
  }
  const change = delta=>{
    selected = (selected+delta+entries.length)%entries.length
    const play = root.querySelectorAll('tbody .listen:enabled')[selected]
    if (play) play.click()
  }
  const toggle = action('Play preview',()=>{
    if (!playing?.audio) return change(0)
    const audio = playing.audio
    if (audio.paused) audio.play().catch(()=>{hint.textContent='Playback blocked by browser'})
    else audio.pause()
  },'play','btn')
  const controls=el('div',null,'controls')
  const sound = action('Mute',()=>{
    muted = !muted
    if (playing?.audio) playing.audio.muted=muted
    sound.setAttribute('aria-pressed',String(muted))
    sound.title = muted ? 'Unmute' : 'Mute'
    sound.setAttribute('aria-label',sound.title)
  },'sound','btn')
  controls.append(sound,action('Previous track',()=>change(-1),'prev','btn'),action('Next track',()=>change(1),'next','btn'))
  function sync(audio) {
    const moving = audio && !audio.paused
    toggle.replaceChildren(icon(moving?'pause':'play'))
    toggle.setAttribute('aria-label',moving?'Pause preview':'Play preview')
    toggle.title = moving?'Pause preview':'Play preview'
    const pct = audio?.duration ? audio.currentTime/audio.duration : 0
    seek.value = String(pct*1000)
    seek.style.setProperty('--pct',(pct*100)+'%')
    if (audio?.duration && audio.currentTime>0) hint.textContent=duration(Math.floor(audio.currentTime)*44100)+' / '+duration(audio.duration*44100)
  }
  transport={
    sync,
    status(t,text) {
      if (t) {
        selected = entries.indexOf(t)
        line.textContent=t.title
      }
      hint.textContent=text
    },
    bind(audio) {
      audio.muted = muted
      audio.ontimeupdate = audio.onplay = audio.onpause = ()=>{ if(playing?.audio===audio) sync(audio) }
      sync(audio)
    }
  }
  top.append(toggle,line,hint,controls)
  bar.append(top,seek)
  return bar
}
function images(a) {
  const pane=el('div',null,'slides')
  let i = 0
  const photo = el('button',null,'photo')
  function show() {
    photo.replaceChildren(bodyImage(a,a.images[i]))
    photo.title = 'View original image'
    prev.disabled = i===0
    next.disabled = i===a.images.length-1
    if(a.images.length>1) photo.setAttribute('aria-label','View '+(a.images[i].endsWith('.png')?'screenshot':'cover')+' '+(i+1)+' of '+a.images.length)
  }
  photo.onclick=()=>{
    $('gallery').querySelector('img').src=a.images[i]
    $('gallery').showModal()
  }
  const prev=action('Previous image',()=>{i--;show()},'up')
  const next=action('Next image',()=>{i++;show()},'down')
  if (a.images.length) {
    show()
    pane.append(prev,photo,next)
  } else pane.append(bodyImage(a))
  return pane
}
function sidebar(a) {
  const side = el('aside')
  side.append(images(a),rating(a))
  const downs = a.release.download_count
  side.append(el('div',(downs!=null ? downloadCount(downs)+' • ' : '')+countLabel(a)+' • '+size(a.release.size),'stats'))
  const buttons=el('div',null,'pack-links')
  const zip=link('Download',a.release.url,'btn')
  zip.prepend(icon('download'))
  zip.title = 'Download ZIP • '+a.release.name
  const version=link(a.release.tag,repo+'/releases/tag/'+a.release.tag,'btn')
  version.title='View GitHub release'
  buttons.append(zip,version,action('Copy link', async e=>{
    const b=e.currentTarget
    try{await navigator.clipboard.writeText(location.href);b.textContent='Copied'}catch{b.textContent='Use address bar'}
    setTimeout(()=>{b.textContent='Copy link'},2500)
  },null,'btn subtle'))
  side.append(buttons)
  if(a.qr) {
    const qr=link('',a.release.url,'qr')
    const img=el('img')
    img.alt='Scan to download the ZIP'
    img.src=a.qr
    qr.append(img)
    side.append(qr)
  }
  if(a.notes) side.append(el('pre',a.notes,'notes'))
  return side
}
function pack(a,p) {
  current=a
  const view=el('article',null,'pack-page')
  const left=el('section',null,'primary')
  const heading=el('h1',displayName(a),'pixel')
  heading.title = [a.title,a.gameJa,a.hardware].filter(Boolean).join(' • ')
  left.append(heading)
  const matched = p.q ? findTracks(a,p.q) : []
  const entries = matched.length ? matched : a.tracks
  const playable = entries.filter(t=>canPlay(a,t))
  if(playable.length) left.append(toolbar(a,playable))
  else if(db.player && db.audio!=='preview') left.append(el('p','This build requires the YRW801 sample ROM.'))
  left.append(metadata(a,true))
  if(a.siblings.length>1) {
    const versions = el('nav',null,'versions')
    versions.append('Other versions ')
    for(const b of a.siblings) if(b!==a) versions.append(link(systemName(b),packUrl(b),'tag'))
    left.append(versions)
  }
  if(entries.length!==a.tracks.length) left.append(link('Show all '+a.tracks.length+' tracks',packUrl(a),'matches'))
  left.append(tracks(entries.map(t=>[a,t])))
  if(db.player && db.audio!=='preview') left.append(localFiles())
  left.append(el('h2','History'))
  const history=el('table',null,'history')
  const fields=history.createTHead().insertRow()
  for(const text of ['Version','Pack author','Release','Download']) fields.append(el('th',text))
  const body=history.createTBody()
  for(const asset of [a.release,...a.history]) {
    const row=body.insertRow()
    row.insertCell().textContent = asset===a.release ? a.version : 'Earlier ZIP'
    const authors=row.insertCell()
    if(asset===a.release) addTags(authors,'authors',a.groups.authors)
    else authors.textContent='—'
    row.insertCell().append(link(asset.tag,repo+'/releases/tag/'+asset.tag),el('small',date(asset.published_at)))
    row.insertCell().append(link('ZIP • '+size(asset.size),asset.url))
  }
  left.append(history)
  if(a.packageHistory) left.append(el('pre',a.packageHistory,'changes'))
  const data=el('details',null,'verification')
  data.append(el('summary','Pack information and checksum'),el('p',a.release.name),
    el('p',[a.system,a.hardware].filter(Boolean).join(' • ')),el('code','SHA-256 '+a.release.sha256))
  left.append(data)
  view.append(left,sidebar(a))
  root.append(view)
}
function route() {
  stop()
  current=null
  file=null
  transport=null
  $('browse').open=false
  const [path,query]=location.hash.slice(1).split('?')
  const [,key,id]=path.split('/')
  const p=Object.fromEntries(new URLSearchParams(query))
  $('query').value=p.q||''
  root.replaceChildren()
  try {
    if (Object.hasOwn(sections,key)) directory(key,p)
    else if (key==='playlist') playlist()
    else if (key==='pack'||(path && !path.startsWith('/'))) {
      const album=db.albums.find(a=>a.id===decodeURIComponent(id||path))
      if (!album) throw new Error('No matching pack.')
      pack(album,p)
    } else listing(p)
    document.title = root.querySelector('h1').textContent+" • Denjhang's VGMRips"
  } catch(e) {
    root.replaceChildren(el('p',e.message,'message'),link('Back to latest packs','#/latest'))
  }
  window.scrollTo(0,0)
}
async function start() {
  const r=await fetch('./index.json')
  if(!r.ok) throw new Error('Pack index not found')
  db=await r.json()
  db.albums.forEach(prepare)
  db.albums.sort((a,b)=>b.release.published_at.localeCompare(a.release.published_at)||sort(a.game,b.game))
  for(const a of db.albums) a.siblings=db.albums.filter(b=>b.game===a.game)
  for(const key of saved) if(!library.has(key)) saved.delete(key)
  $('totals').textContent=unique(db.albums.map(a=>a.game)).length+' games • '+db.albums.length+' packs • '+
    fmt(library.size)+' tracks • '+unique(db.albums.map(a=>a.platform)).length+' systems'
  updateCount()
  $('searchForm').onsubmit=e=>{
    e.preventDefault()
    location.hash=hash({q:$('query').value.trim()})
  }
  $('random').onclick=()=>{
    const choices=db.albums.filter(a=>a!==current)
    location.hash=packUrl(choices[Math.floor(Math.random()*choices.length)])
  }
  $('now').querySelector('button').onclick=stop
  $('gallery').onclick=e=>{if(e.target.tagName!=='IMG')$('gallery').close()}
  document.addEventListener('click',e=>{
    if(!e.target.closest('#browse summary')) $('browse').open=false
  })
  document.addEventListener('keydown',e=>{if(e.key==='Escape') $('browse').open=false})
  window.onhashchange=route
  route()
}
start().catch(e=>{root.textContent='Could not load the archive. '+e.message})
