// SPDX-License-Identifier: GPL-3.0-only
// Build the full arrangement in the background, independent of playback and seeking.
import {createChipState} from './chip-state.js?v=studio-2'
import {studioPage} from './chip-studio.js?v=studio-2'
import {tempoDetector} from './studio-tempo.js?v=studio-2'

self.onmessage=({data})=>{
  try {
    const state=createChipState(data)
    const tempo=tempoDetector(),span=88200
    for(let t=0;t<state.total;t+=span) {
      const page=studioPage(state,t,span)
      page.total=state.total
      tempo.append(page)
      if(page.end===state.total || page.end===4*span || page.end%(10*span)===0)
        page.tempo=tempo.estimate()
      self.postMessage(page)
    }
  } catch(err) {self.postMessage({error:err.message})}
}
