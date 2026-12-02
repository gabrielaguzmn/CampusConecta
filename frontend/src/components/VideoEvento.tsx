import { Check, LoaderCircle, Sparkles } from 'lucide-react'
import type { components } from '../api/schema'
import { enProceso, type VideoEvento } from '../api/video'

type Categoria = components['schemas']['Categoria']

// MEDIA-1 y MEDIA-2 · pantalla sin diseño en Figma, con el estilo de la ficha y del formulario del evento.

/**
 * MEDIA-2: sugerencia de categoría a partir del video, solo para el creador. La IA sugiere y nunca asigna:
 * «Usar esta categoría» rellena el campo (CA-3) y, si la ignora, prevalece lo que eligió. El texto indica que
 * viene del video, para distinguirla de la sugerencia por la imagen (CA-4). Solo se ofrecen categorías activas (CA-7).
 */
export function SugerenciaVideo({
  video,
  categoriasActivas,
  categoriaElegida,
  onUsar,
}: {
  video: VideoEvento
  categoriasActivas: Categoria[]
  categoriaElegida: string
  onUsar: (id: number) => void
}) {
  if (enProceso(video)) {
    return (
      <p role="status" className="flex items-center gap-2 text-[13px] text-texto-secundario">
        <LoaderCircle size={16} className="animate-spin" aria-hidden />
        Analizando el video para sugerir una categoría…
      </p>
    )
  }
  const sugerida = video.estado === 'listo'
    ? categoriasActivas.find((categoria) => categoria.id === video.categoria_sugerida?.id)
    : undefined
  if (!sugerida) {
    // CA-5: el análisis no fue concluyente o falló; el video sigue adjunto.
    return (
      <p role="status" className="text-[13px] text-texto-secundario">
        El análisis del video no sugirió ninguna categoría. El video sigue adjunto al evento.
      </p>
    )
  }
  const enUso = categoriaElegida === String(sugerida.id)
  return (
    <div role="status" className="flex flex-col gap-2 rounded-control bg-badge p-3 md:flex-row md:items-center md:justify-between">
      <p className="flex items-start gap-2 text-[13px] text-texto">
        <Sparkles size={16} className="mt-0.5 shrink-0 text-primario" aria-hidden />
        <span>
          Categoría sugerida a partir del video: <strong>{sugerida.nombre}</strong>
          {video.confianza != null && <span className="text-texto-secundario"> · {Math.round(video.confianza * 100)} % de confianza</span>}
        </span>
      </p>
      {enUso ? (
        <span className="flex shrink-0 items-center gap-1 text-[13px] font-semibold text-primario">
          <Check size={16} aria-hidden />
          En uso
        </span>
      ) : (
        <button
          type="button"
          onClick={() => onUsar(sugerida.id)}
          className="h-9 shrink-0 self-start rounded-pildora px-4 text-sm font-semibold text-primario ring-1 ring-primario md:self-auto"
        >
          Usar esta categoría
        </button>
      )}
    </div>
  )
}

/** MEDIA-1 · CA-1: el video se ve en el detalle del evento. */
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
