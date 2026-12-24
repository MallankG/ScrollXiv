import { useCallback, useEffect } from 'react'
import { Feed } from '../feed/Feed'
import { extendForYou, forYou, loadForYou, rerank, restartForYou, showForYou, whyShown } from '../feed/for-you'
import type { Entry } from '../feed/ReelItem'
import type { FeedItem } from '../recommender'
import { Loading, Message, ProblemPanel } from '../components/Problem'
import { prefs, profile, resetFeed } from '../lib/state'
import { useStore } from '../lib/store'
import { link } from '../lib/router'
import { TopicPicker } from './TopicPicker'

const entryOf = new WeakMap<FeedItem, Entry>()
function toEntry(item: FeedItem): Entry {
  let entry = entryOf.get(item)
  if (!entry) entryOf.set(item, (entry = { paper: item.paper, why: whyShown(item) }))
  return entry
}

export function ForYou() {
  const { welcomed, topics } = useStore(prefs)
  const { signals } = useStore(profile)
  const { status, problem, items, index } = useStore(forYou)

  useEffect(() => void loadForYou(), []) // starts loading while the topics are being picked
  useEffect(rerank, [signals, topics])
  useEffect(() => {
    const again = () => void (forYou.get().status === 'problem' && loadForYou())
    window.addEventListener('online', again)
    return () => window.removeEventListener('online', again)
  }, [])
  const more = useCallback(() => extendForYou(), [])

  if (!welcomed) return <TopicPicker onDone={(picked) => prefs.set((p) => ({ ...p, topics: picked, welcomed: true }))} />
  if (status === 'problem') return <ProblemPanel problem={problem ?? 'failed'} onRetry={() => void loadForYou()} />
  if (status !== 'ready') return <Loading label="Picking papers for you" />
  return (
    <Feed
      entries={items.map(toEntry)} index={index} onIndex={showForYou} onNearEnd={more}
      end={
        <Message topic="reasoning" title="That is everything for now" body="New papers arrive every day. Until then, there is more to look through.">
          <a className="button primary" {...link('/new')}>See what is new</a>
          <button
            type="button" className="button"
            onClick={() => {
              resetFeed()
              restartForYou()
              void loadForYou()
            }}
          >Start over</button>
        </Message>
      }
    />
  )
}
