import {
  DirectionalLight, DoubleSide, HemisphereLight, Mesh, MeshStandardMaterial,
  PerspectiveCamera, Scene, Vector3, WebGLRenderer,
} from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { STLLoader } from 'three/addons/loaders/STLLoader.js'

const rotationStep = Math.PI / 8
const zoomStep = 0.8

export function createStlViewer(canvas: HTMLCanvasElement, viewport: HTMLElement, bytes: ArrayBuffer) {
  const geometry = new STLLoader().parse(bytes)
  geometry.computeBoundingBox()
  const bounds = geometry.boundingBox!
  const size = bounds.getSize(new Vector3())
  const span = Math.max(size.x, size.y, size.z)
  if (!Number.isFinite(span) || span <= 0) {
    geometry.dispose()
    throw new Error('This model has no geometry that can be displayed.')
  }

  // Center and scale the render copy without assigning units to the STL.
  geometry.center()
  geometry.scale(2 / span, 2 / span, 2 / span)
  geometry.computeVertexNormals()
  geometry.computeBoundingSphere()
  const radius = geometry.boundingSphere!.radius

  let renderer: WebGLRenderer
  try {
    const context = canvas.getContext('webgl2', { alpha: true, antialias: true })
    if (!context) throw new Error()
    renderer = new WebGLRenderer({ canvas, context, alpha: true, antialias: true })
  } catch {
    geometry.dispose()
    throw new Error('3D preview needs WebGL 2. Try a browser with WebGL 2 enabled.')
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))

  const scene = new Scene()
  const material = new MeshStandardMaterial({
    color: 0xc67328, roughness: 0.78, side: DoubleSide,
  })
  const mesh = new Mesh(geometry, material)
  mesh.rotation.x = -Math.PI / 2
  scene.add(mesh)
  scene.add(new HemisphereLight(0xffffff, 0x818ca1, 2.1))
  const key = new DirectionalLight(0xfff2df, 2)
  key.position.set(3, 5, 4)
  scene.add(key)

  const camera = new PerspectiveCamera(42, 1, 0.05, 100)
  const direction = new Vector3(1, 0.8, 1).normalize()
  camera.position.copy(direction)
  const controls = new OrbitControls(camera, canvas)
  controls.enablePan = false
  controls.minDistance = radius * 1.2

  function render() {
    renderer.render(scene, camera)
  }

  function resize() {
    const width = Math.max(1, viewport.clientWidth)
    const height = Math.max(1, viewport.clientHeight)
    camera.aspect = width / height
    camera.updateProjectionMatrix()
    renderer.setSize(width, height, false)
    render()
  }

  function reset() {
    const vertical = (camera.fov * Math.PI) / 360
    const horizontal = Math.atan(Math.tan(vertical) * camera.aspect)
    const distance = (1.12 * radius) / Math.sin(Math.min(vertical, horizontal))
    controls.maxDistance = distance * 3
    camera.position.copy(direction).multiplyScalar(distance)
    controls.update()
    render()
  }

  const observer = new ResizeObserver(resize)

  function dispose() {
    observer.disconnect()
    controls.removeEventListener('change', render)
    controls.dispose()
    geometry.dispose()
    material.dispose()
    renderer.dispose()
    renderer.forceContextLoss()
  }

  try {
    resize()
    reset()
    controls.addEventListener('change', render)
    observer.observe(viewport)
  } catch (error) {
    dispose()
    throw error
  }

  return {
    rotateLeft: () => controls.rotateLeft(rotationStep),
    rotateRight: () => controls.rotateLeft(-rotationStep),
    rotateUp: () => controls.rotateUp(rotationStep),
    rotateDown: () => controls.rotateUp(-rotationStep),
    zoomIn: () => controls.dollyIn(zoomStep),
    zoomOut: () => controls.dollyOut(zoomStep),
    reset,
    dispose,
  }
}

export type StlViewer = ReturnType<typeof createStlViewer>
