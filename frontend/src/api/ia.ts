import { api, mensajeDeError } from './client'
import type { components } from './schema'

export type CamposAfiche = components['schemas']['CamposAfiche']

export type ResultadoAfiche =
  | { tipo: 'exito'; campos: CamposAfiche }
  /** 503 con `puede_continuar_manual`, o sin conexión: se sigue completando a mano. */
  | { tipo: 'manual'; mensaje: string }
  /** 429: límite de 10 análisis por minuto y 30 por día. */
  | { tipo: 'limite'; mensaje: string }
  /** 400, 413, 415: el archivo no sirve para analizar. */
  | { tipo: 'error'; mensaje: string }

export const MENSAJE_MANUAL = 'No se pudo leer el afiche; puedes completar los campos manualmente.'
export const MENSAJE_LIMITE = 'Alcanzaste el límite de análisis de afiches. Intenta más tarde o completa los campos manualmente.'

// CREATE-1 (E1): POST /api/ia/imagenes/analizar/. Se envía el archivo original, sin recomprimir:
// cambiar un byte cambia la huella y gasta cuota del proveedor.
export async function analizarAfiche(archivo: File): Promise<ResultadoAfiche> {
  try {
    const { data, error, response } = await api.POST('/api/ia/imagenes/analizar/', {
      body: { imagen: archivo as unknown as string, operaciones: ['ocr'] },
      bodySerializer: () => {
        const datos = new FormData()
        datos.append('imagen', archivo)
        datos.append('operaciones', 'ocr')
        return datos
      },
    })
    if (data?.ocr) return { tipo: 'exito', campos: data.ocr.campos }
    if (response.status === 429) return { tipo: 'limite', mensaje: MENSAJE_LIMITE }
    if (response.status >= 500) return { tipo: 'manual', mensaje: MENSAJE_MANUAL }
    return { tipo: 'error', mensaje: mensajeDeError(error) ?? 'No se pudo analizar la imagen.' }
  } catch {
    return { tipo: 'manual', mensaje: MENSAJE_MANUAL }
  }
}
