import { useEffect, useRef, useState } from 'react'
import type { Config, Data, Layout } from 'plotly.js'

type PlotlyModule = (typeof import('plotly.js-cartesian-dist-min'))['default']

export const COLORS = {
  series: '#257de0',
  surface: '#ffffff',
  ink: '#191919',
  muted: '#666666',
  grid: '#e7e7e7',
  axis: '#c2c2c2',
}

const CONFIG: Partial<Config> = { displayModeBar: false, responsive: true }

const AXIS = { gridcolor: COLORS.grid, linecolor: COLORS.axis, zeroline: false, automargin: true }

/** Factor and response names are user text: stop Plotly reading them as markup. */
export const escapeText = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;')

export function Chart(props: {
  data: Data[]
  layout: Partial<Layout>
  label: string
  height?: number
}) {
  const element = useRef<HTMLDivElement>(null)
  const plotly = useRef<PlotlyModule>(null)
  const [failed, setFailed] = useState(false)
  const { data, layout, height = 340 } = props

  useEffect(() => {
    let active = true
    import('plotly.js-cartesian-dist-min')
      .then(({ default: Plotly }) => {
        if (!active || !element.current) return
        plotly.current = Plotly
        return Plotly.react(
          element.current,
          data,
          {
            height,
            margin: { l: 56, r: 20, t: 12, b: 48 },
            paper_bgcolor: COLORS.surface,
            plot_bgcolor: COLORS.surface,
            font: { family: 'system-ui, "Noto Sans TC", sans-serif', size: 12, color: COLORS.muted },
            hoverlabel: { bgcolor: COLORS.surface, bordercolor: COLORS.axis, font: { color: COLORS.ink } },
            showlegend: false,
            dragmode: false,
            ...layout,
            xaxis: { ...AXIS, ...layout.xaxis },
            yaxis: { ...AXIS, ...layout.yaxis },
          },
          CONFIG,
        )
      })
      .catch(() => active && setFailed(true))
    return () => {
      active = false
    }
  }, [data, layout, height])

  // Purge synchronously: a delayed purge could wipe a chart drawn in the meantime.
  useEffect(() => {
    const node = element.current
    return () => {
      if (node) plotly.current?.purge(node)
    }
  }, [])

  if (failed) return <p className="note">圖表無法載入，請重新整理頁面。</p>
  return <div ref={element} role="img" aria-label={props.label} style={{ height }} />
}
