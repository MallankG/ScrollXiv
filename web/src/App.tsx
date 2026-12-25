import { Component, lazy, Suspense, useEffect, useMemo, type ReactNode } from 'react'
import { Icon, type IconName } from './components/Icon'
import { Loading, Message } from './components/Problem'
import { Toaster } from './components/Toaster'
import { useOnline } from './lib/env'
import { link, parseRoute, useLocation, type Route } from './lib/router'
import { sendWaiting } from './lib/state'
import { ForYou } from './screens/ForYou'
import { NewToday } from './screens/NewToday'
import { PaperPage } from './screens/PaperPage'
import { Saved } from './screens/Saved'
import { Search } from './screens/Search'
import { Settings } from './screens/Settings'

const Admin = lazy(() => import('./admin/Admin'))

const NAV: { to: string; name: Route['name']; label: string; icon: IconName }[] = [
  { to: '/', name: 'for-you', label: 'For You', icon: 'home' },
  { to: '/new', name: 'new', label: 'New Today', icon: 'new' },
  { to: '/search', name: 'search', label: 'Search', icon: 'search' },
  { to: '/saved', name: 'saved', label: 'Saved', icon: 'bookmark' },
  { to: '/settings', name: 'settings', label: 'Settings', icon: 'settings' },
]
const TITLES: Partial<Record<Route['name'], string>> = {
  new: 'New Today', search: 'Search', saved: 'Saved', settings: 'Settings', admin: 'Review',
}

export function App() {
  const url = useLocation()
  const route = useMemo(() => parseRoute(url), [url])
  const online = useOnline()

  useEffect(() => {
    if (online) void sendWaiting()
  }, [online])
  useEffect(() => {
    // Paper pages come with their own title from the server.
    if (route.name !== 'paper') document.title = TITLES[route.name] ? `${TITLES[route.name]} | ScrollXiv` : 'ScrollXiv: research papers in short videos'
  }, [route.name])

  return (
    <div className="app">
      <nav className="nav" aria-label="Main">
        <a className="wordmark" {...link('/')}><img src="/icon.svg" alt="" width="30" height="30" /> ScrollXiv</a>
        {NAV.map(({ to, name, label, icon }) => (
          <a key={to} className="nav-link" {...link(to)} aria-current={route.name === name ? 'page' : undefined}>
            <Icon name={icon} /> <span>{label}</span>
          </a>
        ))}
      </nav>
      <main>
        {!online && <p className="offline-bar" role="status">You are offline. Saved papers still work.</p>}
        <div className="screen">
          <Catch key={route.name}><Screen route={route} url={url} /></Catch>
        </div>
      </main>
      <Toaster />
    </div>
  )
}

function Screen({ route, url }: { route: Route; url: string }) {
  switch (route.name) {
    case 'for-you': return <ForYou />
    case 'new': return <NewToday />
    case 'search': return <Search params={route.params} />
    case 'saved': return <Saved open={new URL(url, location.origin).searchParams.get('open')} />
    case 'settings': return <Settings />
    case 'paper': return <PaperPage key={route.id} id={route.id} />
    case 'admin': return <Suspense fallback={<Loading label="Loading" />}><Admin /></Suspense>
    case 'unknown': return <Message topic="reasoning" title="There is no page here" body="The link may be old or have a typo."><a className="button primary" {...link('/')}>Go to For You</a></Message>
  }
}

/** Keeps one broken screen from taking the whole app down. */
class Catch extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false }
  static getDerivedStateFromError = () => ({ failed: true })
  override render() {
    if (!this.state.failed) return this.props.children
    return (
      <Message topic="safety" title="This page broke" body="Reloading usually fixes it. Your saved papers are safe." alert>
        <button type="button" className="button primary" onClick={() => location.reload()}>Reload</button>
      </Message>
    )
  }
}
