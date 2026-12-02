import type { CamposAfiche } from '../api/ia'

// CREATE-1: traduce las sugerencias del afiche a los campos del formulario de creación.
// El evento guarda inicio y fin como fecha y hora juntas (datetime-local), así que solo se sugieren cuando el afiche
// trae ambas cosas; lo demás se avisa para que el usuario lo complete. Nada se inventa.
export type RutaAfiche = 'nombre' | 'descripcion' | 'ubicacion' | 'fechas.0.inicio' | 'fechas.0.fin'
export type Sugerencia = { valor: string; confianza?: string }

export const ETIQUETAS_AFICHE: Record<RutaAfiche, string> = {
  nombre: 'Nombre del evento',
  descripcion: 'Descripción',
  ubicacion: 'Ubicación',
  'fechas.0.inicio': 'Inicio',
  'fechas.0.fin': 'Fin',
}

const NOMBRES: Record<keyof CamposAfiche, string> = {
  titulo: 'nombre',
  fecha: 'fecha',
  hora: 'hora',
  ubicacion: 'ubicación',
  descripcion: 'descripción',
}

const ORDEN = ['baja', 'media', 'alta']
const menor = (a?: string, b?: string) => (ORDEN.indexOf(a ?? 'alta') <= ORDEN.indexOf(b ?? 'alta') ? a : b)
const fechaLegible = (iso: string) => iso.split('-').reverse().join('/')

export function sugerenciasDeAfiche(campos: CamposAfiche, idsUbicaciones: number[]) {
  const sugerencias: Partial<Record<RutaAfiche, Sugerencia>> = {}
  const avisos: string[] = []
  const { titulo, descripcion, ubicacion, fecha, hora } = campos

  if (titulo.valor) sugerencias.nombre = { valor: titulo.valor, confianza: titulo.confianza }
  if (descripcion.valor) sugerencias.descripcion = { valor: descripcion.valor, confianza: descripcion.confianza }
  if (ubicacion.valor && idsUbicaciones.includes(ubicacion.valor.id)) {
    sugerencias.ubicacion = { valor: String(ubicacion.valor.id), confianza: ubicacion.confianza }
  }
  if (fecha.valor && hora.valor) {
    const confianza = menor(fecha.confianza, hora.confianza)
    sugerencias['fechas.0.inicio'] = { valor: `${fecha.valor}T${hora.valor.inicio}`, confianza }
    if (hora.valor.fin) sugerencias['fechas.0.fin'] = { valor: `${fecha.valor}T${hora.valor.fin}`, confianza }
    else avisos.push('No se identificó la hora de fin: complétala en «Fin».')
  } else if (fecha.valor) {
    avisos.push(`Fecha detectada: ${fechaLegible(fecha.valor)}, sin hora. Complétala en «Inicio» y «Fin».`)
  } else if (hora.valor) {
    avisos.push(`Hora detectada: ${hora.valor.inicio}${hora.valor.fin ? `–${hora.valor.fin}` : ''}, sin fecha. Complétala en «Inicio» y «Fin».`)
  }
  if (fecha.valor && fecha.anio_inferido) avisos.push(`El afiche no indica el año; se sugirió el ${fechaLegible(fecha.valor)}. Confírmalo.`)
  if (fecha.rango) avisos.push('El afiche indica varios días; se sugirió el primero. Añade las demás fechas si hace falta.')

  const faltan = (Object.keys(NOMBRES) as (keyof CamposAfiche)[]).filter((campo) => campos[campo].valor === null)
  if (faltan.length) avisos.unshift(`No se identificó en el afiche: ${faltan.map((c) => NOMBRES[c]).join(', ')}. Complétalo manualmente.`)
  return { sugerencias, avisos }
}
