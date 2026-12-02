import { Check, LoaderCircle, Sparkles, X } from 'lucide-react'
import type { ResultadoAnalisisImagen } from '../api/vision'
import type { components } from '../api/schema'

type Categoria = components['schemas']['Categoria']

export function SugerenciaImagen({
  resultado,
  procesando,
  categoriasActivas,
  categoriaElegida,
  onUsar,
  onIgnorar,
}: {
  resultado?: ResultadoAnalisisImagen
  procesando: boolean
  categoriasActivas: Categoria[]
  categoriaElegida: string
  onUsar: (id: number) => void
  onIgnorar: () => void
}) {
  if (procesando) {
    return (
      <p role="status" className="flex items-center gap-2 text-[13px] text-texto-secundario">
        <LoaderCircle size={16} className="animate-spin" aria-hidden />
        Analizando la imagen para sugerir una categoría…
      </p>
    )
  }
  if (!resultado) return null
  if (resultado.status === 'NO_SUGGESTION') {
    return (
      <p role="status" className="text-[13px] text-texto-secundario">
        La imagen no permitió identificar una categoría con suficiente confianza. Puedes elegirla manualmente.
      </p>
    )
  }
  if (resultado.status === 'FAILED') {
    return (
      <p role="status" className="text-[13px] text-texto-secundario">
        El análisis no está disponible. Puedes elegir la categoría manualmente.
      </p>
    )
  }
  if (!resultado.suggestion_available || !resultado.suggested_category) return null
  const sugerida = categoriasActivas.find((c) => c.id === resultado.suggested_category?.id)
  if (!sugerida) return null
  const enUso = categoriaElegida === String(sugerida.id)
  return (
    <div role="status" className="flex flex-col gap-2 rounded-control bg-badge p-3 md:flex-row md:items-center md:justify-between">
      <p className="flex items-start gap-2 text-[13px] text-texto">
        <Sparkles size={16} className="mt-0.5 shrink-0 text-primario" aria-hidden />
        <span>
          Categoría sugerida a partir de la imagen: <strong>{sugerida.nombre}</strong>
          {resultado.confidence != null && (
            <span className="text-texto-secundario"> · {Math.round(resultado.confidence * 100)} % de confianza</span>
          )}
        </span>
      </p>
      <div className="flex shrink-0 items-center gap-2">
        {enUso ? (
          <span className="flex items-center gap-1 text-[13px] font-semibold text-primario">
            <Check size={16} aria-hidden />
            En uso
          </span>
        ) : (
          <button
            type="button"
            onClick={() => onUsar(sugerida.id)}
            className="h-9 rounded-pildora px-4 text-sm font-semibold text-primario ring-1 ring-primario"
          >
            Usar esta categoría
          </button>
        )}
        <button type="button" onClick={onIgnorar} aria-label="Ignorar sugerencia" className="flex size-9 items-center justify-center text-texto-secundario">
          <X size={16} aria-hidden />
        </button>
      </div>
    </div>
  )
}
