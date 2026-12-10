import { useEffect, useState } from 'react'
import { errorMessage } from '../../services/api.js'
import { getIndicador } from './api.js'

// Pide un indicador y lo vuelve a pedir cuando cambian los filtros o se actualizan los datos.
export function useIndicador(nombre, filtros, version) {
  const [estado, setEstado] = useState({ datos: null, error: '' })

  useEffect(() => {
    let vigente = true
    getIndicador(nombre, filtros)
      .then((datos) => { if (vigente) setEstado({ datos, error: '' }) })
      .catch((falla) => { if (vigente) setEstado({ datos: null, error: errorMessage(falla) }) })
    // Si los filtros cambian antes de que llegue la respuesta, la vieja se ignora.
    return () => { vigente = false }
  }, [nombre, filtros, version])

  return estado
}
