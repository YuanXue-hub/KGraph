<template>
  <div ref="containerRef" class="three-pie">
    <div class="pie-center">
      <div class="pie-total">{{ total }}</div>
      <div class="pie-label">抽取任务</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

interface PieItem {
  name: string
  value: number
  color: string
}

const props = defineProps<{
  data: PieItem[]
  total: number
}>()

const containerRef = ref<HTMLElement>()

let renderer: THREE.WebGLRenderer | null = null
let scene: THREE.Scene | null = null
let camera: THREE.PerspectiveCamera | null = null
let controls: OrbitControls | null = null
let pieGroup: THREE.Group | null = null
let dotTexture: THREE.Texture | null = null
let clock: THREE.Clock | null = null
let raycaster: THREE.Raycaster | null = null
let mouse = new THREE.Vector2()
let hovered: THREE.Points | null = null
let raf = 0
let resizeObserver: ResizeObserver | null = null

const PIE_RADIUS = 1.35
const PIE_THICKNESS = 0.34
const TOTAL_PARTICLES = 2400

function makeDotTexture() {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 64
  const ctx = canvas.getContext('2d')!
  const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32)
  g.addColorStop(0, 'rgba(255,255,255,1)')
  g.addColorStop(0.4, 'rgba(255,255,255,0.9)')
  g.addColorStop(1, 'rgba(255,255,255,0)')
  ctx.fillStyle = g
  ctx.fillRect(0, 0, 64, 64)
  return new THREE.CanvasTexture(canvas)
}

function buildPie() {
  if (!pieGroup) return
  // 清空旧粒子并释放资源
  while (pieGroup.children.length) {
    const pts = pieGroup.children.pop() as THREE.Points
    pts.geometry?.dispose()
    ;(pts.material as THREE.Material)?.dispose()
  }

  const total = props.total || props.data.reduce((s, d) => s + d.value, 0)
  if (total <= 0) return

  if (!dotTexture) dotTexture = makeDotTexture()

  let start = 0
  for (const d of props.data) {
    const angle = (d.value / total) * Math.PI * 2
    const count = Math.max(Math.round((TOTAL_PARTICLES * d.value) / total), 6)
    const positions = new Float32Array(count * 3)
    const baseY = new Float32Array(count)
    const phases = new Float32Array(count)
    const color = new THREE.Color(d.color)

    for (let i = 0; i < count; i++) {
      const r = Math.sqrt(Math.random()) * PIE_RADIUS
      const a = start + Math.random() * angle
      const y = (Math.random() - 0.5) * PIE_THICKNESS
      positions[i * 3] = r * Math.cos(a)
      positions[i * 3 + 1] = y
      positions[i * 3 + 2] = r * Math.sin(a)
      baseY[i] = y
      phases[i] = Math.random() * Math.PI * 2
    }

    const geometry = new THREE.BufferGeometry()
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3))
    const material = new THREE.PointsMaterial({
      color,
      size: 0.055,
      map: dotTexture,
      transparent: true,
      depthWrite: false,
      sizeAttenuation: true,
    })
    const points = new THREE.Points(geometry, material)
    points.userData = { baseY, phases }
    pieGroup.add(points)
    start += angle
  }
}

function applyHover() {
  if (!pieGroup) return
  for (const child of pieGroup.children) {
    const pts = child as THREE.Points
    const mat = pts.material as THREE.PointsMaterial
    if (hovered && pts === hovered) {
      mat.size = 0.09
      mat.opacity = 1
    } else {
      mat.size = 0.055
      mat.opacity = 1
    }
  }
}

function updateHover() {
  if (!raycaster || !camera || !pieGroup) return
  raycaster.setFromCamera(mouse, camera)
  const intersects = raycaster.intersectObjects(pieGroup.children, false)
  const target = intersects.length ? (intersects[0].object as THREE.Points) : null
  if (target !== hovered) {
    hovered = target
    applyHover()
    if (containerRef.value) containerRef.value.style.cursor = hovered ? 'pointer' : 'grab'
  }
}

function onMouseMove(e: MouseEvent) {
  const el = containerRef.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1
  mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1
}

function onMouseLeave() {
  hovered = null
  applyHover()
  if (containerRef.value) containerRef.value.style.cursor = 'grab'
}

function animate() {
  raf = requestAnimationFrame(animate)
  const t = clock?.getElapsedTime() ?? 0
  // 粒子上下浮动（呼吸感）
  if (pieGroup) {
    for (const child of pieGroup.children) {
      const pts = child as THREE.Points
      const pos = pts.geometry.attributes.position
      const baseY = pts.userData.baseY as Float32Array
      const phases = pts.userData.phases as Float32Array
      for (let i = 0; i < baseY.length; i++) {
        pos.array[i * 3 + 1] = baseY[i] + Math.sin(t * 1.6 + phases[i]) * 0.06
      }
      pos.needsUpdate = true
    }
  }
  updateHover()
  controls?.update()
  if (scene && camera && renderer) renderer.render(scene, camera)
}

function init() {
  const el = containerRef.value
  if (!el) return
  const w = el.clientWidth || 1
  const h = el.clientHeight || 1

  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
  renderer.setSize(w, h)
  el.appendChild(renderer.domElement)

  scene = new THREE.Scene()
  clock = new THREE.Clock()

  camera = new THREE.PerspectiveCamera(42, w / h, 0.1, 100)
  camera.position.set(0.4, 2.0, 3.4)
  camera.lookAt(0, 0, 0)

  controls = new OrbitControls(camera, renderer.domElement)
  controls.enableDamping = true
  controls.dampingFactor = 0.08
  controls.enablePan = false
  controls.enableZoom = true
  controls.minDistance = 2.4
  controls.maxDistance = 7
  controls.maxPolarAngle = Math.PI * 0.52
  controls.autoRotate = true
  controls.autoRotateSpeed = 0.6

  pieGroup = new THREE.Group()
  scene.add(pieGroup)
  buildPie()

  raycaster = new THREE.Raycaster()
  raycaster.params.Points = { threshold: 0.12 }

  animate()

  el.addEventListener('mousemove', onMouseMove)
  el.addEventListener('mouseleave', onMouseLeave)

  resizeObserver = new ResizeObserver(() => {
    if (!el || !renderer || !camera) return
    const nw = el.clientWidth || 1
    const nh = el.clientHeight || 1
    camera.aspect = nw / nh
    camera.updateProjectionMatrix()
    renderer.setSize(nw, nh)
  })
  resizeObserver.observe(el)
}

function dispose() {
  cancelAnimationFrame(raf)
  resizeObserver?.disconnect()
  resizeObserver = null
  const el = containerRef.value
  if (el) {
    el.removeEventListener('mousemove', onMouseMove)
    el.removeEventListener('mouseleave', onMouseLeave)
  }
  raycaster = null
  hovered = null
  controls?.dispose()
  controls = null
  if (pieGroup) {
    while (pieGroup.children.length) {
      const pts = pieGroup.children.pop() as THREE.Points
      pts.geometry?.dispose()
      ;(pts.material as THREE.Material)?.dispose()
    }
    pieGroup = null
  }
  dotTexture?.dispose()
  dotTexture = null
  renderer?.dispose()
  renderer?.domElement.remove()
  renderer = null
  scene = null
  camera = null
  clock = null
}

onMounted(init)
onBeforeUnmount(dispose)
watch(() => props.data, buildPie, { deep: true })
</script>

<style scoped>
.three-pie {
  position: relative;
  width: 100%;
  height: 100%;
  cursor: grab;
}
.three-pie:active {
  cursor: grabbing;
}
.three-pie :deep(canvas) {
  display: block;
}
.pie-center {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  text-align: center;
  pointer-events: none;
  z-index: 2;
}
.pie-total {
  font-size: 26px;
  font-weight: 700;
  color: #1d2129;
  line-height: 1.1;
}
.pie-label {
  font-size: 12px;
  color: #86909c;
  margin-top: 2px;
}
</style>
