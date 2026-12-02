import { useState } from 'react'
import { LoaderCircle, Sparkles } from 'lucide-react'
import { analizarAfiche, type CamposAfiche } from '../../api/ia'

type Estado = { tipo: 'idle' } | { tipo: 'analizando' } | { tipo: 'aviso'; mensaje: string }

// CREATE-1: «Prellenar desde afiche». La IA solo sugiere; el formulario sigue siendo editable y, si el análisis
// falla, el usuario continúa a mano sin bloqueos.
export function PrellenarAfiche({ archivo, onSugerencias }: { archivo?: File; onSugerencias: (campos: CamposAfiche) => void }) {
  const [estado, setEstado] = useState<Estado>({ tipo: 'idle' })
  const analizando = estado.tipo === 'analizando'

  async function prellenar() {
    if (!archivo || analizando) return
    setEstado({ tipo: 'analizando' })
    const resultado = await analizarAfiche(archivo)
    if (resultado.tipo === 'exito') {
      onSugerencias(resultado.campos)
      setEstado({ tipo: 'idle' })
    } else {
      setEstado({ tipo: 'aviso', mensaje: resultado.mensaje })
    }
  }

  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        onClick={prellenar}
        disabled={!archivo || analizando}
        aria-busy={analizando}
        className="flex h-10 items-center gap-2 self-start rounded-control border border-borde px-4 text-sm font-semibold text-primario disabled:cursor-not-allowed disabled:opacity-50"
      >
        {analizando ? <LoaderCircle size={16} className="animate-spin" aria-hidden /> : <Sparkles size={16} aria-hidden />}
        {analizando ? 'Analizando…' : 'Prellenar desde afiche'}
      </button>
      <p className="text-[13px] text-texto-secundario">
        {archivo ? 'Lee el texto del afiche y sugiere los datos del evento. Revísalos antes de publicar.' : 'Adjunta el afiche para prellenar el formulario.'}
      </p>
      {estado.tipo === 'aviso' && (
        <p role="status" className="text-[13px] text-texto-secundario">
          {estado.mensaje}
        </p>
      )}
    </div>
  )
}

/** Marca discreta de un campo rellenado por la IA; desaparece en cuanto el usuario cambia el valor. */
export function MarcaIA({ confianza }: { confianza?: string }) {
  return (
    <p className="-mt-2 flex items-center gap-1 text-[12px] text-texto-secundario">
      <Sparkles size={12} aria-hidden />
      Sugerido por IA{confianza === 'baja' ? ' · confianza baja, revísalo' : ''}
    </p>
  )
}
