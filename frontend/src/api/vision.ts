import { tokens } from '../auth/tokens'
import { baseUrl, renovar, todosLosMensajes } from './client'

export type ResultadoAnalisisImagen = {
  status: 'COMPLETED' | 'NO_SUGGESTION' | 'FAILED' | 'PENDING' | 'PROCESSING'
  suggestion_available: boolean
  media_type?: 'image'
  suggested_category: { id: number; name: string } | null
  confidence: number | null
  message?: string
}

async function enviar(url: string, archivo: File) {
  const datos = new FormData()
  datos.append('imagen', archivo)
  return fetch(url, {
    method: 'POST',
    headers: tokens.access() ? { Authorization: `Bearer ${tokens.access()}` } : undefined,
    body: datos,
  })
}

export async function analizarImagen(archivo: File): Promise<{ data?: ResultadoAnalisisImagen; error?: string[] }> {
  try {
    let respuesta = await enviar(`${baseUrl}/api/vision/analizar-imagen/`, archivo)
    if (respuesta.status === 401 && tokens.refresh() && (await renovar())) {
      respuesta = await enviar(`${baseUrl}/api/vision/analizar-imagen/`, archivo)
    }
    const cuerpo = await respuesta.json().catch(() => undefined)
    if (respuesta.ok) return { data: cuerpo as ResultadoAnalisisImagen }
    const mensajes = todosLosMensajes(cuerpo)
    return { error: mensajes.length ? mensajes : ['No se pudo analizar la imagen. Puedes elegir la categoría manualmente.'] }
  } catch {
    // La sugerencia es opcional: una caída de red nunca debe impedir publicar manualmente.
    return { error: ['No se pudo analizar la imagen. Puedes elegir la categoría manualmente.'] }
  }
}
