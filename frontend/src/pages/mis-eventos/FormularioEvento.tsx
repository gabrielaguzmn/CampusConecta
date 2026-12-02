import { useMemo, useRef, useState } from 'react'
import { Controller, useFieldArray, useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useQueryClient } from '@tanstack/react-query'
import { CalendarPlus, CalendarX, Trash2, X } from 'lucide-react'
import { api, todosLosMensajes } from '../../api/client'
import type { CamposAfiche } from '../../api/ia'
import { AsistenteVoz, type CampoVoz } from '../../components/AsistenteVoz'
import { useCategorias, useUbicaciones } from '../../api/queries'
import type { components } from '../../api/schema'
import {
  descartarVideoPrevio,
  subirVideo,
  subirVideoPrevio,
  useVideoEvento,
  useVideoPrevio,
  validarVideo,
  type VideoPrevio,
} from '../../api/video'
import { SugerenciaVideo } from '../../components/VideoEvento'
import { AccionModal } from '../../components/AccionModal'
import { CampoSeleccion } from '../../components/CampoSeleccion'
import { CampoTexto } from '../../components/CampoTexto'
import { Modal } from '../../components/Modal'
import { ETIQUETAS_AFICHE, sugerenciasDeAfiche, type RutaAfiche, type Sugerencia } from '../../lib/afiche'
import { formatoDia, isoALocal, localAIso } from '../../lib/formato'
// Ajusta la ruta si la carpeta del mapa se llama distinto (donde están MapaCampus.tsx y mapa.css).
import { CampoUbicacionMapa } from '../evento/Campoubicacionmapa'
import { MarcaIA, PrellenarAfiche } from './PrellenarAfiche'
import { analizarImagen, type ResultadoAnalisisImagen } from '../../api/vision'
import { SugerenciaImagen } from '../../components/SugerenciaImagen'

type Evento = components['schemas']['Evento']

// PUBLICATION-1 · Figma 34:17 (Mobile) y 34:161 (Desktop). Campos de RF-008 y RF-010 tal cual (G-39).
// Respecto a Figma (G-09, G-43): «Ubicación» es el selector del catálogo (RF-009); «Ubicación exacta» es el detalle
// opcional (RF-010); se añaden «Responsable» y los opcionales; cada fecha pide inicio y fin (G-30, G-31);
// «Detalles» no se incluye porque sus dos ejemplos ya los cubren las fechas y la descripción.
const fecha = z
  .object({
    id: z.number().optional(),
    inicio: z.string().min(1, 'Indica la fecha y hora de inicio.'),
    fin: z.string().min(1, 'Indica la fecha y hora de finalización.'),
  })
  .refine((f) => f.fin > f.inicio, { path: ['fin'], message: 'El fin debe ser posterior al inicio.' })

const esquemaBase = z.object({
  nombre: z.string().trim().min(1, 'Escribe el nombre del evento.'),
  descripcion: z.string().trim().min(1, 'Escribe la descripción del evento.'),
  categoria: z.string().min(1, 'Elige una categoría.'),
  ubicacion: z.string().min(1, 'Elige una ubicación.'),
  detalle_ubicacion: z.string(),
  responsable: z.string().trim().min(1, 'Escribe quién es responsable del evento.'),
  fechas: z.array(fecha),
  cupo: z.string().regex(/^([1-9]\d*)?$/, 'El cupo debe ser un número entero positivo.'),
  contacto: z.string(),
  enlace_externo: z.union([z.literal(''), z.url({ protocol: /^https?$/, error: 'Introduce un enlace que empiece por http:// o https://.' })]),
})
// Al crear hace falta al menos una fecha. Al editar puede no haber ninguna próxima (todas en vivo, finalizadas o
// canceladas) y aun así se pueden corregir los datos del evento (PUBLICATION-3).
const crearEsquema = (editando: boolean) =>
  editando ? esquemaBase : esquemaBase.extend({ fechas: z.array(fecha).min(1, 'Agrega al menos una fecha.') })
type Datos = z.infer<typeof esquemaBase>

const TIPOS_IMAGEN = ['image/jpeg', 'image/png']
const MAX_IMAGEN = 5 * 1024 * 1024 // G-07

function valoresIniciales(evento?: Evento): Datos {
  return {
    nombre: evento?.nombre ?? '',
    descripcion: evento?.descripcion ?? '',
    categoria: evento ? String(evento.categoria.id) : '',
    ubicacion: evento ? String(evento.ubicacion.id) : '',
    detalle_ubicacion: evento?.detalle_ubicacion ?? '',
    responsable: evento?.responsable ?? '',
    // Al editar solo se modifican las fechas próximas (PUBLICATION-3 · criterio 4).
    fechas: evento
      ? evento.fechas.filter((f) => f.estado === 'proxima').map((f) => ({ id: f.id, inicio: isoALocal(f.inicio), fin: isoALocal(f.fin) }))
      : [{ inicio: '', fin: '' }],
    cupo: evento?.cupo ? String(evento.cupo) : '',
    contacto: evento?.contacto ?? '',
    enlace_externo: evento?.enlace_externo ?? '',
  }
}

export function FormularioEvento({ evento, onCerrar }: { evento?: Evento; onCerrar: () => void }) {
  const editando = Boolean(evento)
  const cliente = useQueryClient()
  const categorias = useCategorias()
  const ubicaciones = useUbicaciones()
  const [imagen, setImagen] = useState<File>()
  const [errorImagen, setErrorImagen] = useState<string>()
  // CREATE-2: la categoría sugerida nunca se aplica sola; el usuario la acepta o la ignora.
  const [analizandoImagen, setAnalizandoImagen] = useState(false)
  const [sugerenciaImagen, setSugerenciaImagen] = useState<ResultadoAnalisisImagen>()
  const eleccionImagen = useRef(0)
  // MEDIA-1 · video corto opcional, validado al elegirlo. Al CREAR se sube en ese momento (POST /api/videos/) para que
  // la categoría se sugiera mientras se llena el formulario (MEDIA-2 · CA-2 y CA-3) y se asocia al publicar. Al EDITAR
  // se sube, se reemplaza o se quita (CA-3) al guardar, como los demás cambios.
  const [video, setVideo] = useState<File>()
  const [videoPrevio, setVideoPrevio] = useState<VideoPrevio>()
  const videoPrevioActual = useVideoPrevio(videoPrevio)
  const [quitarVideo, setQuitarVideo] = useState(false)
  const [errorVideo, setErrorVideo] = useState<string>()
  const [validandoVideo, setValidandoVideo] = useState(false)
  const [progresoVideo, setProgresoVideo] = useState<number>()
  const eleccionVideo = useRef(0)
  const videoActual = useVideoEvento(evento?.id, evento?.video)
  // Si el evento se creó pero falló la subida de la imagen o del video, reintentar no debe crearlo otra vez.
  const [idCreado, setIdCreado] = useState<number>()
  const [errores, setErrores] = useState<string[]>([])
  const [mensajeVerificacion, setMensajeVerificacion] = useState<string>()
  const [verificacionPendiente, setVerificacionPendiente] = useState(false)
  const [reintentandoVerificacion, setReintentandoVerificacion] = useState(false)
  const [camposVoz, setCamposVoz] = useState<string[]>([])
  // CREATE-1: sugerencias del afiche y valores pendientes de confirmación del usuario.
  const [sugeridos, setSugeridos] = useState<Partial<Record<RutaAfiche, Sugerencia>>>({})
  const [pendientes, setPendientes] = useState<Partial<Record<RutaAfiche, Sugerencia>>>({})
  const [avisosIA, setAvisosIA] = useState<string[]>([])
  const { register, control, watch, setValue, handleSubmit, formState, getValues } = useForm<Datos>({
    resolver: zodResolver(useMemo(() => crearEsquema(editando), [editando])),
    mode: 'onChange',
    defaultValues: valoresIniciales(evento),
  })
  const fechas = useFieldArray({ control, name: 'fechas' })
  const { errors } = formState
  function registrar(campo: keyof Datos) {
    return register(campo, { onChange: () => setCamposVoz((actuales) => actuales.filter((actual) => actual !== campo)) })
  }
  function agregarFechaPorVoz(valor: { inicio: string; fin: string }) {
    const actuales = watch('fechas')
    const indiceVacio = actuales.findIndex((fecha) => !fecha.inicio && !fecha.fin)
    if (indiceVacio >= 0) {
      setValue(`fechas.${indiceVacio}.inicio`, valor.inicio, { shouldValidate: true, shouldDirty: true })
      setValue(`fechas.${indiceVacio}.fin`, valor.fin, { shouldValidate: true, shouldDirty: true })
      return indiceVacio
    }
    fechas.append(valor)
    return actuales.length
  }
  // «Corregir» una fecha dictada: si es la única fila, se vacía; si no, se quita.
  function quitarFechaPorVoz(indice: number) {
    if (watch('fechas').length <= 1) {
      setValue(`fechas.${indice}.inicio`, '', { shouldDirty: true })
      setValue(`fechas.${indice}.fin`, '', { shouldDirty: true })
      return
    }
    fechas.remove(indice)
  }

  async function elegirImagen(archivo?: File) {
    const eleccion = ++eleccionImagen.current
    setErrorImagen(undefined)
    setImagen(undefined)
    setSugerenciaImagen(undefined)
    setAnalizandoImagen(false)
    if (!archivo) return
    if (!TIPOS_IMAGEN.includes(archivo.type) || archivo.size > MAX_IMAGEN) {
      setErrorImagen('La imagen debe ser JPG o PNG de 5 MB como máximo.')
      return
    }
    setImagen(archivo)
    setAnalizandoImagen(true)
    const resultado = await analizarImagen(archivo)
    // Si ya eligió otro archivo, se descarta la respuesta anterior.
    if (eleccion !== eleccionImagen.current) return
    setAnalizandoImagen(false)
    if (resultado.data) setSugerenciaImagen(resultado.data)
    // Un fallo de sugerencia no bloquea la creación ni el OCR del afiche.
    if (resultado.error) setSugerenciaImagen(undefined)
  }

  function usarSugerencia(ruta: RutaAfiche, sugerencia: Sugerencia) {
    setValue(ruta, sugerencia.valor, { shouldValidate: true, shouldDirty: true })
    setSugeridos((previos) => ({ ...previos, [ruta]: sugerencia }))
  }

  // Solo se rellenan los campos vacíos; los que ya contienen información quedan para confirmación.
  function aplicarSugerencias(campos: CamposAfiche) {
    const { sugerencias, avisos } = sugerenciasDeAfiche(campos, (ubicaciones.data ?? []).map((u) => u.id))
    const conflictos: Partial<Record<RutaAfiche, Sugerencia>> = {}
    for (const [ruta, sugerencia] of Object.entries(sugerencias) as [RutaAfiche, Sugerencia][]) {
      if (ruta.startsWith('fechas.') && fechas.fields.length === 0) continue
      const actual = getValues(ruta)
      if (!actual) usarSugerencia(ruta, sugerencia)
      else if (actual !== sugerencia.valor) conflictos[ruta] = sugerencia
    }
    setPendientes(conflictos)
    setAvisosIA(avisos)
  }

  function marca(ruta: RutaAfiche) {
    const sugerencia = sugeridos[ruta]
    return sugerencia && watch(ruta) === sugerencia.valor ? <MarcaIA confianza={sugerencia.confianza} /> : null
  }

  function datosEventoMultipart(comunes: Record<string, unknown>, fechas?: { inicio: string; fin: string }[]) {
    const formData = new FormData()
    Object.entries(comunes).forEach(([campo, valor]) => {
      if (valor !== null && valor !== undefined) formData.append(campo, String(valor))
    })
    if (fechas) formData.append('fechas', JSON.stringify(fechas))
    if (imagen) formData.append('imagen', imagen)
    if (videoPrevio) formData.append('video', String(videoPrevio.id))
    return formData
  }

  function idEventoDeError(error: unknown): number | undefined {
    if (!error || typeof error !== 'object') return undefined
    const id = (error as { evento_id?: unknown }).evento_id
    return typeof id === 'number' ? id : undefined
  }

  async function elegirVideo(archivo?: File) {
    const eleccion = ++eleccionVideo.current
    setErrorVideo(undefined)
    setVideo(undefined)
    setValidandoVideo(false)
    if (videoPrevio) {
      // Al crear, elegir otro archivo (o ninguno) descarta el que ya se había subido.
      descartarVideoPrevio(videoPrevio.id)
      setVideoPrevio(undefined)
    }
    if (!archivo) return
    setValidandoVideo(true)
    const error = await validarVideo(archivo)
    // Si mientras tanto se eligió otro archivo, este resultado ya no aplica.
    if (eleccion !== eleccionVideo.current) return
    setValidandoVideo(false)
    if (error) {
      setErrorVideo(error)
      return
    }
    if (editando) {
      setVideo(archivo)
      setQuitarVideo(false)
      return
    }
    setProgresoVideo(0)
    const subida = await subirVideoPrevio(archivo, (porcentaje) => {
      if (eleccion === eleccionVideo.current) setProgresoVideo(porcentaje)
    })
    if (eleccion !== eleccionVideo.current) {
      if (subida.video) descartarVideoPrevio(subida.video.id)
      return
    }
    setProgresoVideo(undefined)
    if (subida.video) setVideoPrevio(subida.video)
    else setErrorVideo(subida.errores.join(' '))
  }

  const videoSugerencia = editando ? (videoActual && !video && !quitarVideo ? videoActual : undefined) : videoPrevioActual

  async function refrescarEvento(id: number) {
    cliente.removeQueries({ queryKey: ['video', id] })
    await Promise.all(['mis-eventos', 'eventos', 'mapa', 'evento'].map((clave) => cliente.invalidateQueries({ queryKey: [clave] })))
  }

  // Si se cancela la creación, el video ya subido se descarta (el backend también limpia los que queden).
  function cancelar() {
    if (videoPrevio && !idCreado) descartarVideoPrevio(videoPrevio.id)
    const id = evento?.id ?? idCreado
    if (id) void refrescarEvento(id)
    onCerrar()
  }

  async function guardarVideo(id: number) {
    if (!video && quitarVideo) {
      const { error } = await api.DELETE('/api/eventos/{id}/video/', { params: { path: { id } } })
      return error ? todosLosMensajes(error) : []
    }
    if (!video) return []
    setProgresoVideo(0)
    const mensajes = await subirVideo(id, video, setProgresoVideo)
    setProgresoVideo(undefined)
    return mensajes
  }

  async function enviar(datos: Datos) {
    setErrores([])
    setMensajeVerificacion(undefined)
    const comunes = {
      nombre: datos.nombre,
      descripcion: datos.descripcion,
      categoria: Number(datos.categoria),
      ubicacion: Number(datos.ubicacion),
      detalle_ubicacion: datos.detalle_ubicacion,
      responsable: datos.responsable,
      cupo: datos.cupo ? Number(datos.cupo) : null,
      contacto: datos.contacto,
      enlace_externo: datos.enlace_externo,
    }
    let id = evento?.id ?? idCreado
    let mensajes: string[] = []
    if (!evento && !idCreado) {
      const fechasEnvio = datos.fechas.map((f) => ({ inicio: localAIso(f.inicio), fin: localAIso(f.fin) }))
      const cuerpo = {
        ...comunes,
        fechas: fechasEnvio,
        ...(videoPrevio ? { video: videoPrevio.id } : {}),
        ...(imagen ? { imagen: imagen as unknown as string } : {}),
      }
      const opciones = imagen
        ? { body: cuerpo as never, bodySerializer: () => datosEventoMultipart(comunes, fechasEnvio) }
        : { body: cuerpo }
      const { data, error, response } = await api.POST('/api/eventos/', opciones)
      id = data?.id
      if (response.status === 503) id = id ?? idEventoDeError(error)
      setIdCreado(id)
      // El evento ya tomó el video: no hay que subirlo otra vez ni descartarlo.
      if (id) setVideoPrevio(undefined)
      mensajes = todosLosMensajes(error)
      if (response.status === 503 && id) {
        setVerificacionPendiente(true)
        setErrores(['No pudimos verificar la imagen. El evento sigue sin publicarse; puedes reintentar.'])
        return
      }
      if (data?.verificacion_imagen === 'retenida') {
        setMensajeVerificacion('Tu evento quedó pendiente de revisión. Te avisaremos cuando termine la revisión.')
        return
      }
      if (data?.verificacion_imagen === 'pendiente') {
        setVerificacionPendiente(true)
        setErrores(['No pudimos verificar la imagen. El evento sigue sin publicarse; puedes reintentar.'])
        return
      }
    } else if (evento) {
      const parametros = { params: { path: { id: evento.id } } }
      const resultado = imagen
        ? await api.PATCH('/api/eventos/{id}/', {
            ...parametros,
            body: { ...comunes, imagen: imagen as unknown as string } as never,
            bodySerializer: () => datosEventoMultipart(comunes),
          })
        : await api.PATCH('/api/eventos/{id}/', { ...parametros, body: comunes })
      const { error } = resultado
      mensajes = todosLosMensajes(error)
      if (resultado.response.status === 503) {
        setVerificacionPendiente(true)
        setErrores(['No pudimos verificar la imagen. El evento sigue sin publicarse; puedes reintentar.'])
        return
      }
      if (imagen && resultado.data?.verificacion_imagen === 'retenida') {
        setMensajeVerificacion('La nueva imagen quedó pendiente de revisión. El evento no aparece en el feed ni en el mapa.')
        return
      }
      // PUBLICATION-3 · criterio 2: solo se envían las fechas que cambiaron; las demás no se tocan.
      for (const f of datos.fechas) {
        const original = evento.fechas.find((o) => o.id === f.id)
        const sinCambios = original && isoALocal(original.inicio) === f.inicio && isoALocal(original.fin) === f.fin
        if (!f.id || !original || sinCambios) continue
        const { error: errorFecha } = await api.PATCH('/api/fechas/{id}/', {
          params: { path: { id: f.id } },
          body: { inicio: localAIso(f.inicio), fin: localAIso(f.fin) },
        })
        mensajes.push(...todosLosMensajes(errorFecha))
      }
    }
    if (id && !mensajes.length) mensajes = await guardarVideo(id)
    if (id) {
      // RNF-005: los cambios se ven en la siguiente consulta de Mis Eventos, el feed y el mapa.
      await refrescarEvento(id)
    }
    if (mensajes.length && !evento && id) {
      mensajes = ['El evento ya se publicó, pero falta un archivo. Corrígelo y vuelve a intentarlo, o cierra y agrégalo luego desde «Editar».', ...mensajes]
    }
    if (mensajes.length) setErrores(mensajes)
    else if (!evento) setMensajeVerificacion('Evento publicado correctamente.')
    else onCerrar()
  }

  async function reintentarVerificacion() {
    const id = evento?.id ?? idCreado
    if (!id) return
    setReintentandoVerificacion(true)
    setErrores([])
    const { data, error } = await api.POST('/api/eventos/{id}/verificar-imagen/', { params: { path: { id } } })
    setReintentandoVerificacion(false)
    if (error || !data) {
      setErrores(todosLosMensajes(error).length ? todosLosMensajes(error) : ['No pudimos verificar la imagen. Intenta de nuevo.'])
      return
    }
    setVerificacionPendiente(false)
    await refrescarEvento(id)
    if (data.verificacion_imagen === 'retenida') {
      setMensajeVerificacion('Tu evento quedó pendiente de revisión. Te avisaremos cuando termine la revisión.')
      return
    }
    onCerrar()
  }

  return (
    <Modal titulo={editando ? 'Editar evento' : 'Crear evento'} onCerrar={cancelar} className="p-6 md:p-8">
      <form onSubmit={handleSubmit(enviar)} noValidate className="flex flex-col gap-6">
        {mensajeVerificacion && (
          <div role="status" className="rounded-control bg-badge p-4 text-sm text-texto">
            <p>{mensajeVerificacion}</p>
            <button type="button" onClick={cancelar} className="mt-3 font-semibold text-primario">Entendido</button>
          </div>
        )}
        {verificacionPendiente && (
          <button type="button" disabled={reintentandoVerificacion} onClick={reintentarVerificacion} className="self-start text-sm font-semibold text-primario disabled:opacity-60">
            {reintentandoVerificacion ? 'Verificando imagen…' : 'Reintentar verificación'}
          </button>
        )}
        <div className="flex flex-col gap-4">
          {!editando && (
            <AsistenteVoz
              categorias={(categorias.data ?? []).map((item) => ({ id: item.id, nombre: item.nombre }))}
              ubicaciones={(ubicaciones.data ?? []).map((item) => ({ id: item.id, nombre: item.nombre }))}
              setValue={(campo, valor, opciones) => setValue(campo as CampoVoz & keyof Datos, valor, opciones)}
              appendFecha={agregarFechaPorVoz}
              quitarFecha={quitarFechaPorVoz}
              valorActual={(campo) => String(watch(campo as keyof Datos) ?? '')}
              tieneFecha={() => watch('fechas').some((f) => f.inicio && f.fin)}
              onFieldsVoice={(campos) => setCamposVoz((actuales) => [...new Set([...actuales, ...campos])])}
            />
          )}
          <CampoTexto etiqueta="Nombre del evento" placeholder="Ej. Taller de cerámica" error={errors.nombre?.message} className={camposVoz.includes('nombre') ? 'ring-2 ring-primario rounded-control' : ''} {...registrar('nombre')} />
          {marca('nombre')}
          <CampoTexto etiqueta="Descripción" multilinea placeholder="Describe el evento y qué incluye" error={errors.descripcion?.message} className={camposVoz.includes('descripcion') ? 'ring-2 ring-primario rounded-control' : ''} {...registrar('descripcion')} />
          {marca('descripcion')}
          <CampoSeleccion
            etiqueta="Categoría"
            error={errors.categoria?.message}
            required
            {...registrar('categoria')}
          >
            <option value="" disabled>
              Selecciona una categoría
            </option>
            {categorias.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nombre}
              </option>
            ))}
          </CampoSeleccion>
          {(analizandoImagen || sugerenciaImagen) && (
            <SugerenciaImagen
              resultado={sugerenciaImagen}
              procesando={analizandoImagen}
              categoriasActivas={categorias.data ?? []}
              categoriaElegida={watch('categoria')}
              onUsar={(id) => setValue('categoria', String(id), { shouldValidate: true, shouldDirty: true })}
              onIgnorar={() => setSugerenciaImagen(undefined)}
            />
          )}
          {/* MEDIA-2: sugerencia de categoría a partir del video (al crear, el recién subido; al editar, el guardado);
              se acepta o se ignora (CA-3). */}
          {videoSugerencia && (
            <SugerenciaVideo
              video={videoSugerencia}
              categoriasActivas={categorias.data ?? []}
              categoriaElegida={watch('categoria')}
              onUsar={(id) => setValue('categoria', String(id), { shouldValidate: true, shouldDirty: true })}
            />
          )}
          {/* RF-009: ubicación del catálogo, elegida en el select o tocando el mapa. El campo del formulario es texto
              (como el select original), por eso el id se guarda con String(). */}
          <Controller
            name="ubicacion"
            control={control}
            render={({ field }) => (
              <CampoUbicacionMapa
                ubicaciones={ubicaciones.data ?? []}
                value={field.value ? Number(field.value) : undefined}
                onChange={(id) => field.onChange(String(id))}
                colorCategoria={categorias.data?.find((c) => String(c.id) === watch('categoria'))?.color ?? undefined}
                error={errors.ubicacion?.message}
              />
            )}
          />
          {marca('ubicacion')}
          <CampoTexto etiqueta="Ubicación exacta (opcional)" placeholder="Ej. Sala de arte · Edificio C" className={camposVoz.includes('detalle_ubicacion') ? 'ring-2 ring-primario rounded-control' : ''} {...registrar('detalle_ubicacion')} />
          <CampoTexto etiqueta="Responsable" placeholder="Persona o grupo que organiza" error={errors.responsable?.message} className={camposVoz.includes('responsable') ? 'ring-2 ring-primario rounded-control' : ''} {...registrar('responsable')} />

          <fieldset className="flex flex-col gap-3">
            <legend className="mb-2 text-sm font-semibold">{editando ? 'Sesiones próximas' : 'Fecha o fechas'}</legend>
            {fechas.fields.map((campo, i) => (
              <div key={campo.id} className="flex flex-col gap-2 rounded-control border border-borde p-3">
                <div className="flex items-center justify-between">
                  <p className="text-[13px] font-semibold text-texto-secundario">
                    {editando && campo.id && evento ? `Sesión del ${formatoDia(localAIso(campo.inicio))}` : `Fecha ${i + 1}`}
                  </p>
                  {!editando && fechas.fields.length > 1 && (
                    <button type="button" onClick={() => fechas.remove(i)} aria-label={`Quitar fecha ${i + 1}`} className="flex size-8 items-center justify-center text-texto-secundario">
                      <X size={18} aria-hidden />
                    </button>
                  )}
                </div>
                <div className="grid gap-3 md:grid-cols-2">
                  <CampoTexto etiqueta="Inicio" type="datetime-local" error={errors.fechas?.[i]?.inicio?.message} {...register(`fechas.${i}.inicio`)} />
                  <CampoTexto etiqueta="Fin" type="datetime-local" error={errors.fechas?.[i]?.fin?.message} {...register(`fechas.${i}.fin`)} />
                </div>
                {i === 0 && (marca('fechas.0.inicio') ?? marca('fechas.0.fin'))}
              </div>
            ))}
            {editando && fechas.fields.length === 0 && (
              <p className="text-[13px] text-texto-secundario">No hay sesiones próximas para editar. Las que están en vivo, finalizadas o canceladas no se pueden modificar.</p>
            )}
            {!editando && (
              <>
                <p className="text-[13px] text-texto-secundario">Puedes añadir una o varias sesiones.</p>
                <button type="button" onClick={() => fechas.append({ inicio: '', fin: '' })} className="flex h-8 items-center self-start px-4 text-sm text-primario">
                  + Añadir otra fecha
                </button>
              </>
            )}
          </fieldset>

          <CampoTexto etiqueta="Cupo (opcional)" inputMode="numeric" placeholder="Ej. 20" error={errors.cupo?.message} className={camposVoz.includes('cupo') ? 'ring-2 ring-primario rounded-control' : ''} {...registrar('cupo')} />
          <CampoTexto etiqueta="Contacto (opcional)" placeholder="Correo, teléfono o red del organizador" className={camposVoz.includes('contacto') ? 'ring-2 ring-primario rounded-control' : ''} {...registrar('contacto')} />
          <CampoTexto etiqueta="Enlace (opcional)" type="url" placeholder="https://" error={errors.enlace_externo?.message} className={camposVoz.includes('enlace_externo') ? 'ring-2 ring-primario rounded-control' : ''} {...registrar('enlace_externo')} />
          <CampoTexto
            etiqueta={editando && evento?.imagen ? 'Cambiar imagen (opcional)' : 'Imagen (opcional)'}
            type="file"
            accept="image/jpeg,image/png"
            error={errorImagen}
            onChange={(e) => elegirImagen(e.target.files?.[0])}
            className="[&_input]:py-3 [&_input]:file:mr-3 [&_input]:file:font-semibold [&_input]:file:text-primario"
          />
          {/* CREATE-1: el afiche adjunto prellena valores editables y se conserva como imagen del evento. */}
          {!editando && (
            <div className="flex flex-col gap-3">
              <PrellenarAfiche archivo={imagen} onSugerencias={aplicarSugerencias} />
              {avisosIA.length > 0 && (
                <ul aria-label="Avisos del afiche" className="flex flex-col gap-1 text-[13px] text-texto-secundario">
                  {avisosIA.map((aviso) => <li key={aviso}>{aviso}</li>)}
                </ul>
              )}
              {Object.keys(pendientes).length > 0 && (
                <div className="flex flex-col gap-2 rounded-control border border-borde p-3">
                  <p className="text-[13px] font-semibold">El afiche sugiere otros valores para campos que ya completaste:</p>
                  {(Object.entries(pendientes) as [RutaAfiche, Sugerencia][]).map(([ruta, sugerencia]) => (
                    <div key={ruta} className="flex items-center justify-between gap-3 text-[13px]">
                      <span className="min-w-0 break-words">
                        {ETIQUETAS_AFICHE[ruta]}: «{ruta === 'ubicacion' ? (ubicaciones.data?.find((u) => String(u.id) === sugerencia.valor)?.nombre ?? sugerencia.valor) : sugerencia.valor}»
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          usarSugerencia(ruta, sugerencia)
                          setPendientes(({ [ruta]: _usada, ...resto }) => resto)
                        }}
                        aria-label={`Usar sugerencia para ${ETIQUETAS_AFICHE[ruta]}`}
                        className="shrink-0 font-semibold text-primario"
                      >
                        Usar sugerencia
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
          <div className="flex flex-col gap-2">
            <CampoTexto
              etiqueta={editando && videoActual ? 'Cambiar video (opcional)' : 'Video corto (opcional)'}
              type="file"
              accept="video/mp4,video/webm,video/quicktime"
              error={errorVideo}
              onChange={(e) => elegirVideo(e.target.files?.[0])}
              disabled={progresoVideo !== undefined}
              className="[&_input]:py-3 [&_input]:file:mr-3 [&_input]:file:font-semibold [&_input]:file:text-primario"
            />
            {!errorVideo && (
              <p className="text-[13px] text-texto-secundario">
                {validandoVideo
                  ? 'Revisando el video…'
                  : editando
                    ? 'MP4, WebM o MOV, hasta 60 segundos y 50 MB. Al guardar lo analizaremos para sugerirte una categoría; la verás al volver a editar.'
                    : 'MP4, WebM o MOV, hasta 60 segundos y 50 MB. Lo analizaremos mientras completas el formulario para sugerirte una categoría.'}
              </p>
            )}
            {editando && videoActual && !video && (
              <div className="flex items-center gap-3 text-[13px] text-texto-secundario">
                {quitarVideo ? (
                  <>
                    <span>El video se quitará al guardar.</span>
                    <button type="button" onClick={() => setQuitarVideo(false)} className="font-semibold text-primario">
                      Deshacer
                    </button>
                  </>
                ) : (
                  <button type="button" onClick={() => setQuitarVideo(true)} className="flex items-center gap-1 font-semibold text-primario">
                    <Trash2 size={14} aria-hidden />
                    Quitar video
                  </button>
                )}
              </div>
            )}
            {progresoVideo !== undefined && (
              <div className="flex flex-col gap-1">
                <div
                  role="progressbar"
                  aria-label="Subiendo video"
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={progresoVideo}
                  className="h-2 overflow-hidden rounded-pildora bg-fondo"
                >
                  <div className="h-full bg-accion transition-[width]" style={{ width: `${progresoVideo}%` }} />
                </div>
                <p className="text-[13px] text-texto-secundario">Subiendo video… {progresoVideo} %</p>
              </div>
            )}
          </div>
        </div>

        {errores.length > 0 && (
          <ul role="alert" className="flex flex-col gap-1 text-[13px] text-primario">
            {errores.map((m) => (
              <li key={m}>{m}</li>
            ))}
          </ul>
        )}

        <hr className="border-borde" />
        {/* Desktop (34:161): «Crear evento» y luego «Cancelar», con íconos. Mobile (34:17): al revés, sin íconos y de 44 px. */}
        <div className="flex flex-col-reverse gap-2 md:flex-col">
          <AccionModal
            type="submit"
            variante="principal"
            disabled={
              !formState.isValid ||
              Boolean(mensajeVerificacion) ||
              verificacionPendiente ||
              Boolean(errorImagen) ||
              Boolean(errorVideo) ||
              validandoVideo ||
              progresoVideo !== undefined ||
              formState.isSubmitting
            }
            icono={<CalendarPlus size={20} className="hidden md:block" />}
            className="h-11 gap-0 md:h-13 md:gap-4"
          >
            {editando ? 'Guardar cambios' : 'Crear evento'}
          </AccionModal>
          <AccionModal onClick={cancelar} icono={<CalendarX size={20} className="hidden md:block" />} className="h-11 gap-0 md:h-13 md:gap-4">
            Cancelar
          </AccionModal>
        </div>
      </form>
    </Modal>
  )
}
