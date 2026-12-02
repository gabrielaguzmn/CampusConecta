import { useQuery } from '@tanstack/react-query'
import { tokens } from '../auth/tokens'
import { api, baseUrl, renovar, todosLosMensajes } from './client'
import type { components, paths } from './schema'

export type VideoEvento = components['schemas']['VideoEvento']
/** Video subido al crear un evento, antes de publicarlo (MEDIA-2 · CA-2 y CA-3). */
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
  // Algunos navegadores no leen ciertos MOV (p. ej. HEVC del iPhone): ese caso lo valida el backend.
  if (segundos === undefined) return archivo.type === 'video/quicktime' ? undefined : 'No pudimos leer el video. Prueba con otro archivo MP4, WebM o MOV.'
  if (Number.isFinite(segundos) && segundos > MAX_SEGUNDOS_VIDEO + 0.5) return 'El video debe durar 60 segundos como máximo.'
  return undefined
}

// La subida usa XMLHttpRequest y no openapi-fetch porque fetch no informa el progreso del envío.
const RUTA_VIDEO: keyof paths = '/api/eventos/{id}/video/'
const RUTA_VIDEOS_PREVIOS: keyof paths = '/api/videos/'

function enviar(metodo: 'PUT' | 'POST', url: string, datos: FormData, onProgreso: (porcentaje: number) => void) {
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

async function subir(metodo: 'PUT' | 'POST', ruta: string, archivo: File, onProgreso: (porcentaje: number) => void) {
  const url = `${baseUrl}${ruta}`
  const datos = new FormData()
  datos.append('video', archivo)
  let respuesta = await enviar(metodo, url, datos, onProgreso)
  // Igual que fetchConSesion: ante un 401 se renueva el access una vez y se repite.
  if (respuesta.estado === 401 && tokens.refresh() && (await renovar())) {
    onProgreso(0)
    respuesta = await enviar(metodo, url, datos, onProgreso)
  }
  if (respuesta.estado >= 200 && respuesta.estado < 300) return { cuerpo: respuesta.cuerpo, errores: [] }
  if (respuesta.estado === 0) return { errores: ['No se pudo subir el video. Revisa tu conexión e intenta de nuevo.'] }
  const mensajes = todosLosMensajes(respuesta.cuerpo)
  return { errores: mensajes.length ? mensajes : ['No se pudo subir el video. Intenta de nuevo.'] }
}

/** Al editar: sube o reemplaza el video del evento y devuelve los errores (vacío si salió bien). */
export async function subirVideo(id: number, archivo: File, onProgreso: (porcentaje: number) => void): Promise<string[]> {
  return (await subir('PUT', RUTA_VIDEO.replace('{id}', String(id)), archivo, onProgreso)).errores
}

/**
 * Al crear: sube el video antes de publicar el evento (POST /api/videos/) para que se analice mientras se llena el
 * formulario. Su `id` se envía al crear el evento.
 */
export async function subirVideoPrevio(archivo: File, onProgreso: (porcentaje: number) => void) {
  const { cuerpo, errores } = await subir('POST', RUTA_VIDEOS_PREVIOS, archivo, onProgreso)
  return { video: errores.length ? undefined : (cuerpo as VideoPrevio), errores }
}

/** Descarta un video subido para un evento que no se publicó (se eligió otro o se canceló). Si falla, lo borra la limpieza. */
export function descartarVideoPrevio(id: number) {
  void api.DELETE('/api/videos/{id}/', { params: { path: { id } } }).catch(() => undefined)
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

/** Igual que `useVideoEvento`, para el video subido al crear un evento (GET /api/videos/{id}/). */
export function useVideoPrevio(base: VideoPrevio | undefined) {
  const id = base?.id
  const consulta = useQuery({
    queryKey: ['video-previo', id],
    enabled: id !== undefined && enProceso(base),
    refetchInterval: (q) => (q.state.data === undefined || enProceso(q.state.data) ? 3000 : false),
    queryFn: async (): Promise<VideoPrevio | null> => {
      if (id === undefined) return null
      const { data, error, response } = await api.GET('/api/videos/{id}/', { params: { path: { id } } })
      if (response.status === 404) return null
      if (error || !data) throw error
      return data
    },
  })
  return consulta.data && enProceso(base) ? consulta.data : base
}
