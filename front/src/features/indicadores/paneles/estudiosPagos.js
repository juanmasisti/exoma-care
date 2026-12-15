// Paneles de estudios y pagos (Tomás), en el orden de la historia: demanda, embudo, tiempos, plata.
import CoberturaPorObraSocial from './CoberturaPorObraSocial.jsx'
import Coberturas from './Coberturas.jsx'
import Cuotas from './Cuotas.jsx'
import CuponesPorMedico from './CuponesPorMedico.jsx'
import DuracionPorMes from './DuracionPorMes.jsx'
import EmbudoEstudios from './EmbudoEstudios.jsx'
import EstudiosPorMes from './EstudiosPorMes.jsx'
import EstudiosPorPatologia from './EstudiosPorPatologia.jsx'
import IngresosEnPesos from './IngresosEnPesos.jsx'
import IngresosPorMes from './IngresosPorMes.jsx'
import IngresosPorPatologia from './IngresosPorPatologia.jsx'
import MediosDePago from './MediosDePago.jsx'
import ObrasSociales from './ObrasSociales.jsx'
import ReanalisisPorPatologia from './ReanalisisPorPatologia.jsx'

export const PANELES_ESTUDIOS_PAGOS = [
  EstudiosPorMes, EstudiosPorPatologia, EmbudoEstudios, DuracionPorMes, ReanalisisPorPatologia,
  IngresosPorMes, IngresosEnPesos, ObrasSociales, CoberturaPorObraSocial, Coberturas,
  MediosDePago, Cuotas, CuponesPorMedico, IngresosPorPatologia,
]
