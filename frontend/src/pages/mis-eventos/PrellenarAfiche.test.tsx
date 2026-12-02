import { render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import userEvent from '@testing-library/user-event'
import type { CamposAfiche } from '../../api/ia'
import { tokens } from '../../auth/tokens'
import { sugerenciasDeAfiche } from '../../lib/afiche'
import { json, renderizarApp, simularApi } from '../../test/app'
import { evento } from '../../test/datos'
import { FormularioEvento } from './FormularioEvento'

const usuario = { id: 1, nombre: 'Persona De Prueba', email: 'p@x.test', es_administrador: false }
const categorias = [{ id: 2, nombre: 'Categoría de prueba', color: '#123456' }]
const ubicaciones = [
  { id: 7, nombre: 'Ubicación de prueba' },
  { id: 8, nombre: 'Plazoleta Central', zona: 'E', codigo: 'E:PlazoletaCentral' },
]
const RUTA = 'POST /api/ia/imagenes/analizar/'
const noIdentificado = { valor: null, estado: 'no_identificado' as const }

const campos: CamposAfiche = {
  titulo: { valor: 'Festival de jazz', confianza: 'media' },
  fecha: { valor: '2027-11-15', confianza: 'alta' },
  hora: { valor: { inicio: '16:00', fin: '18:00' }, confianza: 'alta' },
  ubicacion: { valor: { id: 8, nombre: 'Plazoleta Central' }, confianza: 'alta' },
  descripcion: noIdentificado,
}

type Respuestas = Parameters<typeof simularApi>[0]
function iniciar(extra: Respuestas = {}) {
  tokens.guardar({ access: 'acceso', refresh: 'refresco' })
  return simularApi({
    'GET /api/auth/yo/': () => json(usuario),
    'GET /api/categorias/': () => json(categorias),
    'GET /api/ubicaciones/': () => json(ubicaciones),
    'GET /api/normas/': () => json([]),
    'GET /api/mis-eventos/': () => json([]),
    ...extra,
  })
}

async function abrirFormulario() {
  renderizarApp('/mis-eventos')
  await userEvent.click(await screen.findByRole('button', { name: 'Crear evento' }))
  const en = within(screen.getByRole('dialog', { name: 'Crear evento' }))
  await en.findByRole('option', { name: 'Plazoleta Central' })
  return en
}

const afiche = () => new File([new Uint8Array([137, 80, 78, 71, 1, 2, 3])], 'afiche.png', { type: 'image/png' })

async function adjuntar(en: ReturnType<typeof within>, archivo = afiche()) {
  await userEvent.upload(en.getByLabelText('Imagen (opcional)'), archivo)
  return archivo
}

describe('CREATE-1: prellenar desde afiche', () => {
  it('idle: el botón solo se habilita con un afiche adjunto', async () => {
    iniciar()
    const en = await abrirFormulario()
    const boton = en.getByRole('button', { name: 'Prellenar desde afiche' })
    expect(boton).toBeDisabled()
    await adjuntar(en)
    expect(boton).toBeEnabled()
  })

  it('analizando: muestra el estado y evita el doble envío', async () => {
    let responder: (r: Response) => void = () => {}
    const peticiones = iniciar({ [RUTA]: () => new Promise<Response>((r) => (responder = r)) })
    const en = await abrirFormulario()
    await adjuntar(en)
    await userEvent.click(en.getByRole('button', { name: 'Prellenar desde afiche' }))
    const ocupado = await en.findByRole('button', { name: 'Analizando…' })
    expect(ocupado).toBeDisabled()
    await userEvent.click(ocupado)
    expect(peticiones.filter((p) => p.url.includes('/api/ia/'))).toHaveLength(1)
    responder(json({ huella: 'h', desde_cache: false, ocr: { campos } }))
    expect(await en.findByRole('button', { name: 'Prellenar desde afiche' })).toBeEnabled()
  })

  it('éxito: rellena los campos vacíos, los marca y envía el archivo original', async () => {
    const peticiones = iniciar({ [RUTA]: () => json({ huella: 'h', desde_cache: false, ocr: { campos } }) })
    const adjuntos = vi.spyOn(FormData.prototype, 'append')
    const en = await abrirFormulario()
    const archivo = await adjuntar(en)
    await userEvent.click(en.getByRole('button', { name: 'Prellenar desde afiche' }))

    expect(await en.findByDisplayValue('Festival de jazz')).toBeInTheDocument()
    expect(en.getByLabelText('Ubicación *')).toHaveValue('8')
    expect(en.getAllByLabelText('Inicio')[0]).toHaveValue('2027-11-15T16:00')
    expect(en.getAllByLabelText('Fin')[0]).toHaveValue('2027-11-15T18:00')
    expect(en.getByLabelText('Descripción')).toHaveValue('')
    expect(en.getAllByText('Sugerido por IA')).toHaveLength(3)
    expect(en.getByRole('list', { name: 'Avisos del afiche' })).toHaveTextContent('No se identificó en el afiche: descripción.')

    expect(peticiones.filter((p) => p.url.includes('/api/ia/imagenes/analizar/'))).toHaveLength(1)
    // Se envía el mismo File que eligió el usuario (bytes originales, sin recomprimir).
    expect(adjuntos).toHaveBeenCalledWith('imagen', archivo)
    adjuntos.mockRestore()
  })

  it('edición posterior: los campos sugeridos siguen siendo editables y se publican con lo que diga el usuario', async () => {
    const peticiones = iniciar({
      [RUTA]: () => json({ huella: 'h', desde_cache: true, ocr: { campos } }),
      'POST /api/eventos/': () => json({ id: 99 }, 201),
      'PUT /api/eventos/99/imagen/': () => json({ id: 99 }),
    })
    const en = await abrirFormulario()
    await adjuntar(en)
    await userEvent.click(en.getByRole('button', { name: 'Prellenar desde afiche' }))
    const nombre = await en.findByDisplayValue('Festival de jazz')
    await userEvent.clear(nombre)
    await userEvent.type(nombre, 'Festival de jazz 2027')
    expect(en.getAllByText('Sugerido por IA')).toHaveLength(2)
    await userEvent.type(en.getByLabelText('Descripción'), 'Descripción propia')
    await userEvent.selectOptions(en.getByLabelText('Categoría'), '2')
    await userEvent.type(en.getByLabelText('Responsable'), 'Club de jazz')
    await userEvent.click(en.getByRole('button', { name: 'Crear evento' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    const publicacion = peticiones.find((p) => p.method === 'POST' && p.url.endsWith('/api/eventos/'))!
    expect(await publicacion.json()).toMatchObject({ nombre: 'Festival de jazz 2027', ubicacion: 8, descripcion: 'Descripción propia' })
    // D6: el afiche queda como imagen del evento, sin pedir una segunda carga.
    expect(peticiones.some((p) => p.method === 'PUT' && p.url.endsWith('/api/eventos/99/imagen/'))).toBe(true)
  })

  it('no sobrescribe lo ya escrito: pide confirmación', async () => {
    iniciar({ [RUTA]: () => json({ huella: 'h', desde_cache: false, ocr: { campos } }) })
    const en = await abrirFormulario()
    await userEvent.type(en.getByLabelText('Nombre del evento'), 'Mi nombre')
    await adjuntar(en)
    await userEvent.click(en.getByRole('button', { name: 'Prellenar desde afiche' }))
    expect(await en.findByText('Nombre del evento: «Festival de jazz»')).toBeInTheDocument()
    expect(en.getByLabelText('Nombre del evento')).toHaveValue('Mi nombre')
    await userEvent.click(en.getByRole('button', { name: 'Usar sugerencia para Nombre del evento' }))
    expect(en.getByLabelText('Nombre del evento')).toHaveValue('Festival de jazz')
  })

  it('503: mensaje no bloqueante y el formulario sigue disponible', async () => {
    iniciar({
      [RUTA]: () => json({ detail: 'x', code: 'analisis_no_disponible', puede_continuar_manual: true }, 503),
    })
    const en = await abrirFormulario()
    await adjuntar(en)
    await userEvent.click(en.getByRole('button', { name: 'Prellenar desde afiche' }))
    expect(await en.findByText('No se pudo leer el afiche; puedes completar los campos manualmente.')).toHaveAttribute('role', 'status')
    await userEvent.type(en.getByLabelText('Nombre del evento'), 'Manual')
    expect(en.getByLabelText('Nombre del evento')).toHaveValue('Manual')
    expect(en.getByRole('button', { name: 'Prellenar desde afiche' })).toBeEnabled()
  })

  it('429: mensaje de límite de uso', async () => {
    iniciar({ [RUTA]: () => json({ detail: 'Throttled' }, 429) })
    const en = await abrirFormulario()
    await adjuntar(en)
    await userEvent.click(en.getByRole('button', { name: 'Prellenar desde afiche' }))
    expect(await en.findByText(/Alcanzaste el límite de análisis de afiches\./)).toHaveAttribute('role', 'status')
  })

  it('no aparece al editar un evento', async () => {
    iniciar()
    render(
      <QueryClientProvider client={new QueryClient()}>
        <FormularioEvento evento={evento()} onCerrar={() => {}} />
      </QueryClientProvider>,
    )
    expect(await screen.findByRole('dialog', { name: 'Editar evento' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Prellenar desde afiche' })).not.toBeInTheDocument()
  })
})

describe('CREATE-1: traducción de sugerencias al formulario', () => {
  it('sin hora no se sugiere inicio ni fin (no se inventa la hora)', () => {
    const { sugerencias, avisos } = sugerenciasDeAfiche({ ...campos, hora: noIdentificado }, [8])
    expect(sugerencias['fechas.0.inicio']).toBeUndefined()
    expect(avisos).toContain('Fecha detectada: 15/11/2027, sin hora. Complétala en «Inicio» y «Fin».')
  })

  it('año inferido y ubicación fuera del catálogo', () => {
    const { sugerencias, avisos } = sugerenciasDeAfiche(
      { ...campos, fecha: { valor: '2027-11-15', confianza: 'baja', anio_inferido: true } },
      [7],
    )
    expect(sugerencias.ubicacion).toBeUndefined()
    expect(sugerencias['fechas.0.inicio']).toEqual({ valor: '2027-11-15T16:00', confianza: 'baja' })
    expect(avisos).toContain('El afiche no indica el año; se sugirió el 15/11/2027. Confírmalo.')
  })
})
