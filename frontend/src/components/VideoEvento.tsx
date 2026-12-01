import { Clapperboard, LoaderCircle } from 'lucide-react'
import { enProceso, type VideoEvento } from '../api/video'

// MVP3 · pantalla sin diseño en Figma, con el estilo de la ficha del evento.

/**
 * Estado de la clasificación del tipo de actividad. Mientras el backend procesa, lo indica; cuando termina,
 * muestra la actividad. Si no se pudo identificar, solo se avisa al creador (`mostrarFallo`): para el público
 * el video se ve igual, sin etiqueta.
 */
export function EstadoVideo({ video, mostrarFallo = false }: { video: VideoEvento; mostrarFallo?: boolean }) {
  if (enProceso(video)) {
    return (
      <p role="status" className="flex items-center gap-2 text-[13px] text-texto-secundario">
        <LoaderCircle size={16} className="animate-spin" aria-hidden />
        Procesando video: identificando el tipo de actividad…
      </p>
    )
  }
  if (video.estado === 'listo' && video.tipo_actividad) {
    return (
      <p className="flex items-center gap-2 self-start rounded-pildora bg-badge px-3 py-1.5 text-[13px] font-semibold text-primario">
        <Clapperboard size={16} aria-hidden />
        Actividad: {video.tipo_actividad}
      </p>
    )
  }
  if (!mostrarFallo) return null
  return <p className="text-[13px] text-texto-secundario">No se pudo identificar el tipo de actividad. El video sigue publicado.</p>
}

export function ReproductorVideo({ video, titulo }: { video: VideoEvento; titulo: string }) {
  return (
    <video
      src={video.url}
      controls
      preload="metadata"
      playsInline
      aria-label={`Video de ${titulo}`}
      className="max-h-[420px] w-full rounded-control bg-texto"
    />
  )
}
