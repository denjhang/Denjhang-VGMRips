// A cursor contains data only. It can keep advancing while another page is open.
export function createQueue(albums, canPlay) {
  const packs = albums.map(a=>({
    album:a, url:'#/pack/'+encodeURIComponent(a.id),
    entries:a.tracks.filter(t=>canPlay(a,t)).map(t=>[a,t])
  })).filter(pack=>pack.entries.length)

  return function step({entries,index,url}, direction=1) {
    const next=index+direction
    if (entries[next]) return {entries,index:next,url}
    if (!packs.length) return {entries,index:direction>0 ? 0 : entries.length-1,url}
    // A filtered list, playlist or alternate recording rejoins the home
    // ranking after the game that supplied its final track.
    const [album]=entries[index]
    const at=packs.findIndex(p=>p.album.game===album.game && p.album.part===album.part)
    const start=at<0 && direction<0 ? 0 : at
    const pack=packs[(start+direction+packs.length)%packs.length]
    return {entries:pack.entries,index:direction>0 ? 0 : pack.entries.length-1,url:pack.url}
  }
}
