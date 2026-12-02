import { useQuery } from '@tanstack/react-query'
import { tokens } from '../auth/tokens'
import { api, baseUrl, renovar, todosLosMensajes } from './client'
import type { components, paths } from './schema'

export type VideoEvento = components['schemas']['VideoEvento']
export type VideoPrevio = components['schemas']['VideoPrevio']

// MVP3 · video corto del evento. Límites del contrato (PUT /api/eventos/{id}/video/); el backend los vuelve a validar.
export const TIPOS_VIDEO = ['video/mp4', 'video/webm', 'video/quicktime']
export const MAX_VIDEO = 50 * 1024 * 1024
export const MAX_SEGUNDOS_VIDEO = 60

export const enProceso = (video?: VideoEvento | null) => video?.estado === 'pendiente' || video?.estado === 'procesando'

// Duración leída de los metadatos del archivo. `Infinity` (algunos WebM grabados en el navegador no la traen) se
// deja pasar y la valida el backend; `undefined` significa que el navegador no pudo leer el archivo.
function duracion(archivo: File): Promise<number | undefined> {
  return new Promise((resolver) => {
    const url = URL.createObjectURL(archivo)
    const video = document.createElement('video')
    const terminar = (valor: number | undefined) => {
      URL.revokeObjectURL(url)
      resolver(valor)
    }
    video.preload = 'metadata'
    video.onloadedmetadata = () => terminar(Number.isNaN(video.duration) ? undefined : video.duration)
    video.onerror = () => terminar(undefined)
    video.src = url
  })
}

export async function validarVideo(archivo: File): Promise<string | undefined> {
  if (!TIPOS_VIDEO.includes(archivo.type)) return 'El video debe ser MP4, WebM o MOV.'
  if (archivo.size > MAX_VIDEO) return 'El video debe pesar 50 MB como máximo.'
  const segundos = await duracion(archivo)
  if (segundos === undefined) return 'No pudimos leer el video. Prueba con otro archivo MP4, WebM o MOV.'
  if (Number.isFinite(segundos) && segundos > MAX_SEGUNDOS_VIDEO + 0.5) return 'El video debe durar 60 segundos como máximo.'
  return undefined
}

// La subida usa XMLHttpRequest y no openapi-fetch porque fetch no informa el progreso del envío.
const RUTA_VIDEO: keyof paths = '/api/eventos/{id}/video/'

function enviar(url: string, metodo: 'POST' | 'PUT', datos: FormData, onProgreso: (porcentaje: number) => void) {
  return new Promise<{ estado: number; cuerpo: unknown }>((resolver) => {
    const xhr = new XMLHttpRequest()
    xhr.open(metodo, url)
    const access = tokens.access()
    if (access) xhr.setRequestHeader('Authorization', `Bearer ${access}`)
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgreso(Math.round((e.loaded * 100) / e.total))
    }
    xhr.onload = () => {
      let cuerpo: unknown
      try {
        cuerpo = JSON.parse(xhr.responseText)
      } catch {
        cuerpo = undefined
      }
      resolver({ estado: xhr.status, cuerpo })
    }
    xhr.onerror = () => resolver({ estado: 0, cuerpo: undefined })
    xhr.send(datos)
  })
}

/** Sube el video y devuelve los mensajes de error (vacío si salió bien). La clasificación sigue en el backend. */
export async function subirVideo(id: number, archivo: File, onProgreso: (porcentaje: number) => void): Promise<string[]> {
  const url = `${baseUrl}${RUTA_VIDEO.replace('{id}', String(id))}`
  const datos = new FormData()
  datos.append('video', archivo)
  let respuesta = await enviar(url, 'PUT', datos, onProgreso)
  // Igual que fetchConSesion: ante un 401 se renueva el access una vez y se repite.
  if (respuesta.estado === 401 && tokens.refresh() && (await renovar())) {
    onProgreso(0)
    respuesta = await enviar(url, 'PUT', datos, onProgreso)
  }
  if (respuesta.estado >= 200 && respuesta.estado < 300) return []
  if (respuesta.estado === 0) return ['No se pudo subir el video. Revisa tu conexión e intenta de nuevo.']
  const mensajes = todosLosMensajes(respuesta.cuerpo)
  return mensajes.length ? mensajes : ['No se pudo subir el video. Intenta de nuevo.']
}

/** Sube un video antes de crear el evento para mostrar su categoría sugerida durante el formulario. */
export async function subirVideoPrevio(archivo: File, onProgreso: (porcentaje: number) => void): Promise<{ video?: VideoPrevio; errores: string[] }> {
  const datos = new FormData()
  datos.append('video', archivo)
  let respuesta = await enviar(`${baseUrl}/api/videos/`, 'POST', datos, onProgreso)
  if (respuesta.estado === 401 && tokens.refresh() && (await renovar())) {
    onProgreso(0)
    respuesta = await enviar(`${baseUrl}/api/videos/`, 'POST', datos, onProgreso)
  }
  if (respuesta.estado >= 200 && respuesta.estado < 300 && respuesta.cuerpo) return { video: respuesta.cuerpo as VideoPrevio, errores: [] }
  if (respuesta.estado === 0) return { errores: ['No se pudo subir el video. Revisa tu conexión e intenta de nuevo.'] }
  const errores = todosLosMensajes(respuesta.cuerpo)
  return { errores: errores.length ? errores : ['No se pudo subir el video. Intenta de nuevo.'] }
}

export async function descartarVideoPrevio(id: number) {
  await api.DELETE('/api/videos/{id}/', { params: { path: { id } } })
}

/** Video previo al día, consultado mientras su análisis sigue en curso. */
export function useVideoPrevio(base: VideoPrevio | undefined) {
  const consulta = useQuery({
    queryKey: ['video-previo', base?.id],
    enabled: base !== undefined && enProceso(base),
    refetchInterval: (q) => (q.state.data === undefined || enProceso(q.state.data) ? 3000 : false),
    queryFn: async (): Promise<VideoPrevio | undefined> => {
      if (!base) return undefined
      const { data, error, response } = await api.GET('/api/videos/{id}/', { params: { path: { id: base.id } } })
      if (response.status === 404) return undefined
      if (error || !data) throw error
      return data
    },
  })
  return consulta.data !== undefined && enProceso(base) ? consulta.data : base
}

/**
 * Video del evento al día: parte del que trae el evento y, mientras está «pendiente» o «procesando», consulta
 * GET /api/eventos/{id}/video/ cada 3 segundos hasta que termina la clasificación.
 */
export function useVideoEvento(id: number | undefined, base: VideoEvento | null | undefined) {
  const consulta = useQuery({
    queryKey: ['video', id],
    enabled: id !== undefined && enProceso(base),
    refetchInterval: (q) => (q.state.data === undefined || enProceso(q.state.data) ? 3000 : false),
    queryFn: async (): Promise<VideoEvento | null> => {
      if (id === undefined) return null
      const { data, error, response } = await api.GET('/api/eventos/{id}/video/', { params: { path: { id } } })
      if (response.status === 404) return null
      if (error || !data) throw error
      return data
    },
  })
  return consulta.data !== undefined && enProceso(base) ? consulta.data : base
}
