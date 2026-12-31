// Turns the response surfaces of a report by dragging. No libraries, so the file works offline.
'use strict'
const BLUES = [[204, 227, 253], [157, 200, 247], [106, 171, 241], [51, 140, 237], [35, 112, 205], [23, 87, 172], [14, 61, 126]]
const START = { turn: -0.75, tilt: 0.45 }

function blue(share) {
  const at = Math.min(Math.max(share, 0), 1) * (BLUES.length - 1)
  const i = Math.min(Math.floor(at), BLUES.length - 2)
  return BLUES[i].map((c, k) => Math.round(c + (BLUES[i + 1][k] - c) * (at - i)))
}

const short = (value) => String(Number(value.toPrecision(3)))

function view(box, data) {
  const canvas = box.querySelector('canvas')
  const draw2d = canvas.getContext('2d')
  const readout = box.querySelector('output')
  const values = data.z.flat().filter((v) => v !== null)
  let [low, high] = [Math.min(...values), Math.max(...values)]
  if (high - low < 1e-9 * Math.max(Math.abs(high), 1)) [low, high] = [low - 0.5, high + 0.5]
  const angle = { ...START }
  const [nx, ny] = [data.x.length, data.y.length]
  const px = (i) => (2 * i) / (nx - 1) - 1
  const py = (j) => (2 * j) / (ny - 1) - 1
  const pz = (v) => (1.3 * (v - low)) / (high - low) - 0.65
  let nodes = []

  function draw() {
    const width = canvas.clientWidth
    const height = canvas.clientHeight
    const ratio = window.devicePixelRatio || 1
    canvas.width = width * ratio
    canvas.height = height * ratio
    draw2d.setTransform(ratio, 0, 0, ratio, 0, 0)
    const scale = Math.min(width / 3.5, height / 2.9)
    const [ct, st, cp, sp] = [Math.cos(angle.turn), Math.sin(angle.turn), Math.cos(angle.tilt), Math.sin(angle.tilt)]
    // Screen position and depth; larger depth is nearer.
    const project = (x, y, z) => {
      const [side, back] = [x * ct - y * st, x * st + y * ct]
      return [width / 2 + scale * side, height / 2 - scale * (z * cp + back * sp), z * sp - back * cp]
    }
    const line = (a, b) => {
      draw2d.beginPath()
      draw2d.moveTo(a[0], a[1])
      draw2d.lineTo(b[0], b[1])
      draw2d.stroke()
    }
    draw2d.lineWidth = 1
    draw2d.strokeStyle = '#d5d5d5'
    for (const t of [-1, -0.5, 0, 0.5, 1]) {
      line(project(t, -1, -0.65), project(t, 1, -0.65))
      line(project(-1, t, -0.65), project(1, t, -0.65))
    }

    nodes = data.z.map((row, j) => row.map((v, i) => (v === null ? null : [...project(px(i), py(j), pz(v)), i, j])))
    const faces = []
    for (let j = 0; j < ny - 1; j++)
      for (let i = 0; i < nx - 1; i++) {
        const corners = [[j, i], [j, i + 1], [j + 1, i + 1], [j + 1, i]].filter(([b, a]) => nodes[b][a])
        if (corners.length < 3) continue
        const points = corners.map(([b, a]) => nodes[b][a])
        const mean = (list) => list.reduce((sum, v) => sum + v, 0) / list.length
        faces.push({
          points,
          // A light grid line on every fifth row and column shows the shape.
          lines: corners.length < 4 ? [] : [...(j % 5 ? [] : [[0, 1]]), ...(i % 5 ? [] : [[0, 3]])],
          depth: mean(points.map((p) => p[2])),
          color: `rgb(${blue((mean(corners.map(([b, a]) => data.z[b][a])) - low) / (high - low))})`,
        })
      }
    faces.sort((a, b) => a.depth - b.depth)
    draw2d.lineWidth = 0.6
    for (const face of faces) {
      draw2d.beginPath()
      face.points.forEach((p, k) => (k ? draw2d.lineTo(p[0], p[1]) : draw2d.moveTo(p[0], p[1])))
      draw2d.closePath()
      draw2d.fillStyle = face.color
      draw2d.fill()
      draw2d.strokeStyle = face.color // closes the seams
      draw2d.stroke()
      draw2d.strokeStyle = 'rgba(255,255,255,.75)'
      for (const [a, b] of face.lines) line(face.points[a], face.points[b])
    }

    // Label the two edges of the floor nearest to the reader, and the leftmost upright.
    draw2d.fillStyle = '#4d5661'
    draw2d.font = '13px system-ui, "Noto Sans TC", sans-serif'
    draw2d.textBaseline = 'middle'
    const text = (label, point, away) => {
      const reach = Math.hypot(point[0] - away[0], point[1] - away[1]) || 1
      const [dx, dy] = [(point[0] - away[0]) / reach, (point[1] - away[1]) / reach]
      draw2d.textAlign = dx > 0.35 ? 'left' : dx < -0.35 ? 'right' : 'center'
      const room = draw2d.measureText(label).width
      const [left, right] = dx > 0.35 ? [0, room] : dx < -0.35 ? [room, 0] : [room / 2, room / 2]
      const x = Math.min(Math.max(point[0] + 10 * dx, left + 2), width - right - 2)
      draw2d.fillText(label, x, Math.min(Math.max(point[1] + 14 * dy, 8), height - 8))
    }
    const sx = project(0, -1, 0)[2] > project(0, 1, 0)[2] ? -1 : 1
    const sy = project(-1, 0, 0)[2] > project(1, 0, 0)[2] ? -1 : 1
    const floor = -0.65
    const center = project(0, 0, floor)
    text(short(data.x[0]), project(-1, sx, floor), project(-1, 0, floor))
    text(short(data.x[nx - 1]), project(1, sx, floor), project(1, 0, floor))
    text(data.labels[0], project(0, sx * 1.22, floor), center)
    text(short(data.y[0]), project(sy, -1, floor), project(0, -1, floor))
    text(short(data.y[ny - 1]), project(sy, 1, floor), project(0, 1, floor))
    text(data.labels[1], project(sy * 1.22, 0, floor), center)
    const upright = [[-1, -1], [-1, 1], [1, -1], [1, 1]].sort((a, b) => project(...a, 0)[0] - project(...b, 0)[0])[0]
    draw2d.strokeStyle = '#a9b2bc'
    line(project(...upright, -0.65), project(...upright, 0.65))
    draw2d.textAlign = 'left'
    const top = project(...upright, 0.65)
    draw2d.fillText(short(high), Math.max(top[0] - 34, 2), top[1])
    draw2d.fillText(`高度：${data.labels[2]}`, 2, 10)
    const foot = project(...upright, -0.65)
    draw2d.fillText(short(low), Math.max(foot[0] - 34, 2), foot[1] - 14)
  }

  function turn(dx, dy) {
    angle.turn -= dx
    angle.tilt = Math.min(Math.max(angle.tilt + dy, 0.05), 1.5)
    draw()
  }

  canvas.addEventListener('pointerdown', (event) => canvas.setPointerCapture(event.pointerId))
  canvas.addEventListener('pointermove', (event) => {
    if (event.buttons) return turn(event.movementX * 0.01, event.movementY * 0.01)
    const { left, top } = canvas.getBoundingClientRect()
    let best = null
    for (const p of nodes.flat()) {
      if (!p) continue
      const far = Math.hypot(p[0] - event.clientX + left, p[1] - event.clientY + top)
      // Of the points under the pointer, take the nearest to the reader.
      if (far < 12 && (!best || p[2] > best[2])) best = p
    }
    readout.textContent = best
      ? `${data.labels[0]} ${short(data.x[best[3]])}，${data.labels[1]} ${short(data.y[best[4]])}：預測值 ${Number(data.z[best[4]][best[3]].toPrecision(4))}`
      : ''
  })
  canvas.addEventListener('keydown', (event) => {
    const step = { ArrowLeft: [-0.1, 0], ArrowRight: [0.1, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[event.key]
    if (!step) return
    event.preventDefault()
    turn(...step)
  })
  box.querySelector('button').addEventListener('click', () => {
    Object.assign(angle, START)
    draw()
  })
  new ResizeObserver(draw).observe(canvas)
}

for (const box of document.querySelectorAll('.view')) {
  box.hidden = false
  view(box, JSON.parse(box.querySelector('script').textContent))
}
