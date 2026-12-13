import React, { useState } from "react"
import { ChevronLeft, ChevronRight, MessageSquarePlus } from "lucide-react"

export const timecode = (s) =>
  Math.floor(s / 60) + ":" + String(Math.floor(s % 60)).padStart(2, "0")

export function VideoReview({
  media,
  player,
  instanceKey,
  notes,
  at,
  mark,
  focus,
}) {
  const [duration, loaded] = useState(0)
  const [playhead, move] = useState(0)
  const end = Math.max(0, Math.ceil(duration) - 1)
  const points = notes
    .flatMap((n) => [
      n,
      ...(n.moments || []).map((m, i) => ({
        ...m,
        id: n.id + "-" + i,
        hash: n.hash,
      })),
    ])
    .filter((n) => n.at != null && n.hash === media.hash)
    .sort((a, b) => a.at - b.at)
  function seek(second, edit = false) {
    const pos = Math.max(0, Math.min(second, duration))
    const v = player.current
    v.pause()
    v.currentTime = pos
    move(pos)
    if (edit) {
      mark(pos)
      focus()
    }
  }
  return (
    <div className="cut">
      <video
        ref={player}
        controls
        preload="metadata"
        playsInline
        src={"/preview/" + instanceKey + "/" + media.hash}
        onLoadedMetadata={(e) => {
          if (Number.isFinite(e.target.duration)) loaded(e.target.duration)
        }}
        onTimeUpdate={(e) => move(e.target.currentTime)}
      />
      <div className="scrub">
        <input
          aria-label="Video second"
          type="range"
          min="0"
          max={end}
          step="1"
          value={Math.min(end, Math.floor(playhead))}
          disabled={!duration}
          onChange={(e) => seek(+e.target.value)}
        />
        {duration > 0 &&
          points.map((n) => (
            <button
              type="button"
              className="cue"
              aria-label={"Jump to " + timecode(n.at)}
              title={timecode(n.at) + " · " + n.text}
              key={n.id}
              onClick={() => seek(n.at)}
              style={{
                left: Math.min(100, (n.at / Math.max(1, end)) * 100) + "%",
              }}
            />
          ))}
      </div>
      <div className="transport">
        <button
          type="button"
          aria-label="Back one second"
          disabled={!duration}
          onClick={() => seek(Math.floor(playhead) - 1)}
        >
          <ChevronLeft size={16} />
        </button>
        <time>
          {timecode(playhead)} / {timecode(duration)}
        </time>
        <button
          type="button"
          aria-label="Forward one second"
          disabled={!duration}
          onClick={() => seek(Math.min(end, Math.floor(playhead) + 1))}
        >
          <ChevronRight size={16} />
        </button>
        <button
          type="button"
          className="pinTime"
          disabled={!duration}
          onClick={() => seek(Math.floor(player.current.currentTime), true)}
        >
          <MessageSquarePlus size={15} />
          Comment at {timecode(playhead)}
        </button>
      </div>
      {points.length > 0 && (
        <div className="moments">
          {points.map((n) => (
            <button type="button" key={n.id} onClick={() => seek(n.at)}>
              <time>{timecode(n.at)}</time>
              {n.text}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
