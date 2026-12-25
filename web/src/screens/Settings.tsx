import { useState } from 'react'
import { Dialog } from '../components/Dialog'
import { restartForYou } from '../feed/for-you'
import { prefs, resetFeed, showToast, type Prefs } from '../lib/state'
import { useStore } from '../lib/store'
import { TopicGrid } from './TopicPicker'

export function Settings() {
  const p = useStore(prefs)
  const [asking, setAsking] = useState(false)
  const set = (part: Partial<Prefs>) => prefs.set((old) => ({ ...old, ...part }))
  return (
    <div className="page settings">
      <h1>Settings</h1>

      <section>
        <h2>Your topics</h2>
        <p className="quiet">Papers on these topics get a head start in For You.</p>
        <TopicGrid picked={p.topics} onChange={(topics) => set({ topics, welcomed: true })} />
      </section>

      <section>
        <h2>Your feed</h2>
        <p className="quiet">What you watch, like, save and skip shapes your feed. That history stays on this device.</p>
        <button type="button" className="button" onClick={() => setAsking(true)}>Reset my feed</button>
      </section>

      <section>
        <h2>Playback</h2>
        <Switch label="Captions" note="Shown on every video." on={p.captions} onChange={(captions) => set({ captions })} />
        <Switch label="Use less data" note="Videos wait for a tap and nothing loads ahead. Turns on by itself on slow connections." on={p.dataSaver} onChange={(dataSaver) => set({ dataSaver })} />
      </section>

      <section>
        <h2>Privacy</h2>
        <Switch
          label="Share anonymous activity" on={p.shareActivity} onChange={(shareActivity) => set({ shareActivity })}
          note="Tells us which papers get watched or skipped, so good ones reach more people. No name, no account, deleted after 90 days."
        />
        <p className="quiet">Likes, saves and video requests are always counted, once per device.</p>
      </section>

      <section className="about">
        <h2>About ScrollXiv</h2>
        <p>ScrollXiv turns arXiv papers into short videos and cards. It is free, open source and has no accounts.</p>
        <p>Videos are AI-generated and checked by a person before they appear. They can still be wrong, so every sentence links to the part of the paper it comes from. They do not replace reading the paper.</p>
        <p>The drawings on cards show the topic. They are decoration, not figures from the paper.</p>
        <p>Are you an author and want something fixed or removed? Open the paper here and choose Report a problem.</p>
        <p>Thank you to arXiv for use of its open access interoperability. ScrollXiv is not made or endorsed by arXiv.</p>
        <p><a href="https://github.com/MallankG/ScrollXiv" target="_blank" rel="noreferrer">Source code, MIT license</a></p>
      </section>

      {asking && (
        <Dialog title="Reset your feed?" onClose={() => setAsking(false)}>
          <p>This forgets what you watched, liked and skipped, so papers you have seen can appear again. Your topics and saved papers stay.</p>
          <div className="buttons">
            <button
              type="button" className="button danger"
              onClick={() => {
                resetFeed()
                restartForYou()
                setAsking(false)
                showToast('Your feed starts fresh')
              }}
            >Reset my feed</button>
            <button type="button" className="button" onClick={() => setAsking(false)}>Keep it</button>
          </div>
        </Dialog>
      )}
    </div>
  )
}

function Switch({ label, note, on, onChange }: { label: string; note: string; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <label className="switch">
      <span><strong>{label}</strong><span className="quiet">{note}</span></span>
      <input type="checkbox" role="switch" checked={on} onChange={(e) => onChange(e.target.checked)} />
    </label>
  )
}
