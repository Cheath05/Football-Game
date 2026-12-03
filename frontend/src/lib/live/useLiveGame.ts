import { useEffect, useState, useSyncExternalStore } from 'react'

import type { LiveClientMessage, LiveServerMessage } from '../../api/types'
import { LiveDirector, type LiveView } from './director'

const RETRIES = [500, 1000, 2000, 4000, 8000] // ms before each reconnection attempt, then every 8 s

/** A live game's WebSocket (/api/live/{id}/ws) and its director. If the connection drops, it
 * reconnects; the server's `init` carries the game's state, and the director resumes from it (asking
 * again for a snap that never came). */
export function useLiveGame(liveId: string): { view: LiveView; director: LiveDirector } {
  const [director] = useState(() => new LiveDirector((message) => socket.send(message)))
  const view = useSyncExternalStore(director.subscribe, director.getSnapshot)

  useEffect(() => {
    let ws: WebSocket | null = null
    let closed = false
    let attempt = 0
    let timer = 0
    const connect = () => {
      const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${protocol}://${window.location.host}/api/live/${encodeURIComponent(liveId)}/ws`)
      socket.current = ws
      ws.onopen = () => {
        attempt = 0
      }
      ws.onmessage = (event) => {
        let message: LiveServerMessage
        try {
          message = JSON.parse(String(event.data)) as LiveServerMessage
        } catch {
          return
        }
        director.receive(message)
        if (message.type === 'end') closed = true // nothing more to come: don't reconnect
      }
      ws.onclose = () => {
        if (closed) return
        director.connection('reconnecting')
        timer = window.setTimeout(connect, RETRIES[Math.min(attempt++, RETRIES.length - 1)])
      }
    }
    connect()
    return () => {
      closed = true
      window.clearTimeout(timer)
      ws?.close()
      socket.current = null
    }
  }, [liveId, director])

  useEffect(() => () => director.destroy(), [director])
  return { view, director }
}

// The open socket, for the director's messages. Messages sent while it's down are dropped: the
// director asks again once the server's `init` comes back.
const socket = {
  current: null as WebSocket | null,
  send(message: LiveClientMessage) {
    if (this.current?.readyState === WebSocket.OPEN) this.current.send(JSON.stringify(message))
  },
}
