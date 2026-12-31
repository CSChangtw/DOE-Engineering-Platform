import { useEffect, useRef, useState, type RefObject } from 'react'
import type { Camera, Config, Data, Layout } from 'plotly.js'

type PlotlyModule = (typeof import('plotly.js-cartesian-dist-min'))['default']

export const COLORS = {
  series: '#257de0',
  surface: '#ffffff',
  ink: '#191919',
  muted: '#666666',
  grid: '#e7e7e7',
  axis: '#c2c2c2',
}

const CONFIG: Partial<Config> = { displayModeBar: false, responsive: true, scrollZoom: false }

// Each is a large download, so it is only fetched when such a chart is shown.
const ENGINES = {
  flat: () => import('plotly.js-cartesian-dist-min'),
  solid: () => import('plotly.js-gl3d-dist-min'),
}

const AXIS = { gridcolor: COLORS.grid, linecolor: COLORS.axis, zeroline: false, automargin: true }

/** Factor and response names are user text: stop Plotly reading them as markup. */
export const escapeText = (text: string) => text.replace(/&/g, '&amp;').replace(/</g, '&lt;')

export type View = { revision: unknown; camera: Partial<Camera> }

export function Chart(props: {
  data: Data[]
  layout: Partial<Layout>
  label: string
  height?: number
  /** For charts with a 3D scene. Fixed for the life of the chart: give the two kinds different keys. */
  solid?: boolean
  /** Where the angle of a 3D chart is kept while new data load, until layout.uirevision changes. */
  view?: RefObject<View | null>
}) {
  const element = useRef<HTMLDivElement>(null)
  const plotly = useRef<PlotlyModule>(null)
  const [failed, setFailed] = useState(false)
  const { data, layout, height = 340, solid = false, view } = props

  useEffect(() => {
    let active = true
    ENGINES[solid ? 'solid' : 'flat']()
      .then(({ default: Plotly }) => {
        if (!active || !element.current) return
        plotly.current = Plotly
        const camera = view?.current?.revision === layout.uirevision ? view?.current?.camera : undefined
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
            ...(solid && camera && { scene: { ...layout.scene, camera } }),
            ...(!solid && { xaxis: { ...AXIS, ...layout.xaxis }, yaxis: { ...AXIS, ...layout.yaxis } }),
          },
          CONFIG,
        )
      })
      .catch(() => active && setFailed(true))
    const node = element.current as { layout?: Partial<Layout> } | null
    return () => {
      active = false
      const camera = node?.layout?.scene?.camera
      if (view && camera) view.current = { revision: layout.uirevision, camera }
    }
  }, [data, layout, height, solid, view])

  // Purge synchronously: a delayed purge could wipe a chart drawn in the meantime.
  useEffect(() => {
    const node = element.current
    return () => {
      if (node) plotly.current?.purge(node)
    }
  }, [])

  if (failed) return <p className="note">圖表無法載入，請重新整理頁面。</p>
  return (
    <div
      ref={element}
      role="img"
      aria-label={props.label}
      style={{ height }}
      // A 3D scene swallows the wheel even when it does not zoom: keep the page scrolling.
      onWheelCapture={solid ? (event) => event.stopPropagation() : undefined}
    />
  )
}
