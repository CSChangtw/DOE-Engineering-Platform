import { useCallback, useEffect, useRef, useState } from 'react'

/** Current route, e.g. ['designs', 'DSN-0001', 'data'] for #/designs/DSN-0001/data */
export function useRoute(): string[] {
  const read = () => window.location.hash.replace(/^#\/?/, '').split('/').filter(Boolean)
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const update = () => {
      setRoute(read())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return route
}

export function go(path: string) {
  window.location.hash = `#/${path}`
}

/** Load data for `key`; the previous data stays visible while reloading the same key. */
export function useLoad<T>(key: string, load: () => Promise<T>) {
  const [state, setState] = useState<{ key: string; data?: T; error?: unknown }>({ key })
  const latest = useRef(load)
  latest.current = load
  const request = useRef(0)
  const reload = useCallback(async () => {
    const id = ++request.current
    try {
      const data = await latest.current()
      if (id === request.current) setState({ key, data })
    } catch (error) {
      if (id === request.current) setState({ key, error })
    }
  }, [key])
  useEffect(() => {
    void reload()
    return () => {
      request.current++
    }
  }, [reload])
  const current = state.key === key ? state : { key }
  return { data: current.data, error: current.error, reload }
}

/** Run a user action, tracking whether it is busy and why it failed. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const run = async (action: () => Promise<void>) => {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (caught) {
      setError(caught)
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, run }
}
