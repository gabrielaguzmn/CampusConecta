import { useState } from 'react'
import { Expand } from 'lucide-react'
import { useCasos, useRefrescar, useRetenciones, type Caso, type EstadoCaso } from '../../api/admin'
import { api } from '../../api/client'
import { useNormas } from '../../api/queries'
import { AccionModal } from '../../components/AccionModal'
import { CampoSeleccion } from '../../components/CampoSeleccion'
import { CampoTexto } from '../../components/CampoTexto'
import { Chip } from '../../components/Chip'
import { Modal } from '../../components/Modal'
import { Cargando, Errores, ModalMotivo, Pildora, useAccion } from './comunes'

// ADMIN-2 · RF-026, RF-031: casos agrupados por evento con estados pendiente por revisión, en revisión y revisado.
const ESTADOS: Record<EstadoCaso, string> = { pendiente: 'Pendiente por revisión', en_revision: 'En revisión', revisado: 'Revisado' }
const NOMBRES_RIESGO: Record<string, string> = {
  adult: 'Adulto',
  spoof: 'Falsificación o parodia',
  medical: 'Médico',
  violence: 'Violencia',
  racy: 'Sugerente',
}
const fechaRetencion = new Intl.DateTimeFormat('es-CO', {
  timeZone: 'America/Bogota',
  dateStyle: 'medium',
  timeStyle: 'short',
})

function nivelesRiesgo(caso: Caso): [string, string][] {
  const evidencia = caso.resultado_analisis
  if (!evidencia || typeof evidencia !== 'object' || !('resultado' in evidencia)) return []
  const resultado = evidencia.resultado
  if (!resultado || typeof resultado !== 'object') return []
  return Object.entries(resultado)
    .filter(([clave, valor]) => clave in NOMBRES_RIESGO && typeof valor === 'string')
    .map(([clave, valor]) => [NOMBRES_RIESGO[clave], String(valor)])
}

function TarjetaRetencion({ caso }: { caso: Caso }) {
  const normas = useNormas()
  const refrescar = useRefrescar()
  const { enviando, errores, ejecutar } = useAccion()
  const [verImagenCompleta, setVerImagenCompleta] = useState(false)
  const [ocultando, setOcultando] = useState(false)
  const [norma, setNorma] = useState('')
  const [explicacion, setExplicacion] = useState('')
  const [errorExplicacion, setErrorExplicacion] = useState<string>()
  const ruta = { params: { path: { id: caso.id } } }

  async function confirmarOcultamiento() {
    if (!norma) return
    if (!explicacion.trim()) {
      setErrorExplicacion('Escribe una explicación para ocultar el evento.')
      return
    }
    await ejecutar(
      () =>
        api.PATCH('/api/admin/casos/{id}/', {
          ...ruta,
          body: {
            estado: 'revisado',
            decision_ocultar: true,
            norma: Number(norma) as NonNullable<Caso['reportes'][number]['causa']>,
            explicacion,
          },
        }),
      async () => {
        await refrescar()
        setOcultando(false)
      },
    )
  }

  return (
    <article aria-label={`Evento pendiente de revisión: ${caso.evento.nombre}`} className="flex flex-col gap-4 rounded-tarjeta bg-superficie p-5 shadow-tarjeta md:p-6">
      <div className="flex flex-col gap-3 md:flex-row">
        {caso.evento.imagen && (
          <button
            type="button"
            onClick={() => setVerImagenCompleta(true)}
            aria-label={`Ampliar imagen y ver análisis de ${caso.evento.nombre}`}
            title="Ampliar imagen y ver análisis"
            className="group relative block w-full shrink-0 overflow-hidden rounded-control bg-fondo text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primario md:w-56"
          >
            <img src={caso.evento.imagen} alt={`Imagen del evento ${caso.evento.nombre}`} className="max-h-64 w-full object-contain" />
            <span className="absolute inset-x-0 bottom-0 flex items-center justify-center gap-2 bg-texto/70 px-3 py-2 text-sm font-semibold text-superficie opacity-100 transition-opacity md:opacity-0 md:group-hover:opacity-100 md:group-focus-visible:opacity-100">
              <Expand size={16} aria-hidden />
              Ampliar imagen
            </span>
          </button>
        )}
        <div className="flex flex-1 flex-col gap-2">
          <div className="flex flex-wrap gap-2">
            <Pildora tono="alerta">Pendiente de revisión</Pildora>
            {caso.fecha_retencion && <Pildora>{fechaRetencion.format(new Date(caso.fecha_retencion))}</Pildora>}
          </div>
          <h3 className="text-lg font-bold">{caso.evento.nombre}</h3>
          <p className="text-[13px] text-texto-secundario">Creado por {caso.evento.creador.nombre} · {caso.evento.creador.email}</p>
          <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-[13px]">
            {nivelesRiesgo(caso).map(([nombre, nivel]) => (
              <div key={nombre}>
                <dt className="font-semibold">{nombre}</dt>
                <dd className="text-texto-secundario">{nivel}</dd>
              </div>
            ))}
          </dl>
        </div>
      </div>
      <Errores mensajes={errores} />
      <div className="flex flex-col gap-2 sm:flex-row">
        <AccionModal
          variante="principal"
          disabled={enviando}
          onClick={() => ejecutar(() => api.POST('/api/moderacion/casos/{id}/aprobar/', ruta), refrescar)}
        >
          Aprobar publicación
        </AccionModal>
        <AccionModal variante="destructiva" disabled={enviando} onClick={() => setOcultando(true)}>
          Ocultar evento
        </AccionModal>
      </div>
      {ocultando && (
        <Modal titulo="Ocultar evento" onCerrar={() => setOcultando(false)}>
          <p className="text-sm text-texto-secundario">El creador verá la norma y explicación, y recibirá un correo.</p>
          <CampoSeleccion etiqueta="Norma incumplida" required value={norma} onChange={(e) => setNorma(e.target.value)}>
            <option value="" disabled>Selecciona una norma</option>
            {normas.data?.map((item) => <option key={item.id} value={item.id}>{item.id}. {item.nombre}</option>)}
          </CampoSeleccion>
          <CampoTexto etiqueta="Explicación obligatoria" multilinea value={explicacion} error={errorExplicacion} onChange={(e) => { setExplicacion(e.target.value); setErrorExplicacion(undefined) }} />
          <AccionModal variante="destructiva" disabled={!norma || !explicacion.trim() || enviando} onClick={confirmarOcultamiento}>
            Confirmar ocultamiento
          </AccionModal>
        </Modal>
      )}
      {verImagenCompleta && caso.evento.imagen && (
        <Modal
          titulo={`Análisis de imagen: ${caso.evento.nombre}`}
          onCerrar={() => setVerImagenCompleta(false)}
          ancho="max-w-6xl"
          className="p-4 md:p-6"
        >
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1.5fr)_minmax(260px,0.8fr)]">
            <img
              src={caso.evento.imagen}
              alt={`Imagen ampliada del evento ${caso.evento.nombre}`}
              className="max-h-[72vh] min-h-0 w-full rounded-control bg-fondo object-contain"
            />
            <div className="flex flex-col gap-4">
              <div>
                <h3 className="font-semibold">{caso.evento.nombre}</h3>
                <p className="mt-1 text-sm text-texto-secundario">
                  Creado por {caso.evento.creador.nombre} · {caso.evento.creador.email}
                </p>
                {caso.fecha_retencion && (
                  <p className="mt-1 text-sm text-texto-secundario">
                    Retenido el {fechaRetencion.format(new Date(caso.fecha_retencion))}
                  </p>
                )}
              </div>
              <div>
                <h4 className="mb-2 text-sm font-semibold">Resultado del análisis</h4>
                <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
                  {nivelesRiesgo(caso).map(([nombre, nivel]) => (
                    <div key={nombre}>
                      <dt className="font-medium">{nombre}</dt>
                      <dd className="text-texto-secundario">{nivel}</dd>
                    </div>
                  ))}
                </dl>
              </div>
            </div>
          </div>
        </Modal>
      )}
    </article>
  )
}

function TarjetaCaso({ caso }: { caso: Caso }) {
  const normas = useNormas()
  const refrescar = useRefrescar()
  const { enviando, errores, ejecutar } = useAccion()
  const [decidiendo, setDecidiendo] = useState(false)
  const [ocultando, setOcultando] = useState(false)
  const estado = caso.estado ?? 'pendiente'
  const ruta = { params: { path: { id: caso.id } } }

  return (
    <article aria-label={`Caso de ${caso.evento.nombre}`} className="flex flex-col gap-4 rounded-tarjeta bg-superficie p-5 shadow-tarjeta md:p-6">
      <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
        <div className="flex flex-col gap-1">
          <h3 className="text-lg font-bold">{caso.evento.nombre}</h3>
          <p className="text-[13px] text-texto-secundario">
            Creado por {caso.evento.creador.nombre} · {caso.evento.creador.email}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Pildora tono={estado === 'revisado' ? 'neutro' : 'suave'}>{ESTADOS[estado]}</Pildora>
          {estado === 'revisado' && <Pildora tono={caso.decision_ocultar ? 'alerta' : 'ok'}>{caso.decision_ocultar ? 'Evento oculto' : 'Evento visible'}</Pildora>}
        </div>
      </div>
      <hr className="border-borde" />
      <div className="flex flex-col gap-3">
        <p className="text-[13px] font-semibold">
          {caso.reportes.length} {caso.reportes.length === 1 ? 'reporte' : 'reportes'}
        </p>
        <ul className="flex flex-col gap-3">
          {caso.reportes.map((r) => (
            <li key={r.id} className="flex flex-col gap-1 rounded-control bg-fondo p-3 text-[13px]">
              <span className="font-semibold">
                Norma {r.causa}
                {normas.data ? `: ${normas.data.find((n) => n.id === r.causa)?.nombre ?? ''}` : ''}
              </span>
              <span className="text-texto-secundario">{r.usuario.nombre}</span>
              {r.detalles && <span className="text-texto-secundario">{r.detalles}</span>}
            </li>
          ))}
        </ul>
      </div>
      <Errores mensajes={errores} />
      {/* ADMIN-2 · criterio 2: pendiente → en revisión → revisado */}
      {estado === 'pendiente' && (
        <AccionModal disabled={enviando} onClick={() => ejecutar(() => api.PATCH('/api/admin/casos/{id}/', { ...ruta, body: { estado: 'en_revision', explicacion: '' } }), refrescar)}>
          Pasar a revisión
        </AccionModal>
      )}
      {estado === 'en_revision' && (
        <AccionModal variante="principal" onClick={() => setDecidiendo(true)}>
          Marcar como revisado
        </AccionModal>
      )}

      {/* ADMIN-2 · criterio 3: al revisar se decide si el evento se oculta */}
      {decidiendo && (
        <Modal titulo="Decisión del caso" onCerrar={() => setDecidiendo(false)}>
          <p className="text-sm text-texto-secundario">¿El evento «{caso.evento.nombre}» incumple las normas de uso?</p>
          <Errores mensajes={errores} />
          <div className="flex flex-col gap-2">
            <AccionModal variante="destructiva" onClick={() => (setDecidiendo(false), setOcultando(true))}>
              Ocultar el evento
            </AccionModal>
            <AccionModal
              disabled={enviando}
              onClick={() =>
                ejecutar(
                  () => api.PATCH('/api/admin/casos/{id}/', { ...ruta, body: { estado: 'revisado', decision_ocultar: false, explicacion: '' } }),
                  async () => (await refrescar(), setDecidiendo(false)),
                )
              }
            >
              Mantener visible
            </AccionModal>
          </div>
        </Modal>
      )}
      {ocultando && (
        <ModalMotivo
          titulo="Ocultar evento"
          texto="El evento dejará de verse en el mapa y el feed. Su creador verá la marca de oculto con este motivo y recibirá un correo."
          boton="Ocultar evento"
          onCerrar={() => setOcultando(false)}
          onConfirmar={async (motivo) => {
            const r = await api.PATCH('/api/admin/casos/{id}/', { ...ruta, body: { estado: 'revisado', decision_ocultar: true, ...motivo } })
            if (r.response.ok) await refrescar()
            return r
          }}
        />
      )}
    </article>
  )
}

export function AdminReportes() {
  const [estado, setEstado] = useState<EstadoCaso>()
  const casos = useCasos(estado)
  const retenciones = useRetenciones()
  return (
    <section className="flex flex-col gap-6">
      <section className="flex flex-col gap-4" aria-labelledby="retenciones-title">
        <h2 id="retenciones-title" className="text-xl font-bold">Contenido pendiente de revisión</h2>
        <Cargando consulta={retenciones} vacio={retenciones.data?.length === 0}>
          <ul className="grid gap-6 md:grid-cols-2">
            {retenciones.data?.map((caso) => <li key={caso.id}><TarjetaRetencion caso={caso} /></li>)}
          </ul>
        </Cargando>
      </section>
      <h2 className="text-xl font-bold">Reportes de usuarios</h2>
      <div className="flex gap-2 overflow-x-auto rounded-tarjeta bg-superficie p-4 [scrollbar-width:none]">
        <Chip activo={!estado} onClick={() => setEstado(undefined)}>
          Todos
        </Chip>
        {(Object.keys(ESTADOS) as EstadoCaso[]).map((e) => (
          <Chip key={e} activo={estado === e} onClick={() => setEstado(e)}>
            {ESTADOS[e]}
          </Chip>
        ))}
      </div>
      <Cargando consulta={casos} vacio={casos.data?.length === 0}>
        <ul className="grid gap-6 md:grid-cols-2">
          {casos.data?.map((c) => (
            <li key={c.id}>
              <TarjetaCaso caso={c} />
            </li>
          ))}
        </ul>
      </Cargando>
    </section>
  )
}
