import { Archive, BarChart3, BookOpen, CalendarCheck, CalendarClock, ChevronRight, ClipboardList, Dna, FileText, FlaskConical, History, LayoutDashboard, LogOut, MessageCircle, Package, Route as RouteIcon, ShieldCheck, Stethoscope, Ticket, Truck, UserCog, Users } from 'lucide-react'
import { Link, NavLink, useLocation, useSearchParams } from 'react-router-dom'
import { setSession } from '../../services/session.js'
import { useSimulatorEnabled } from '../../features/logistica/simulador/api.js'
import { TRANSPORT_ROLES } from '../../features/logistica/roles.js'
import { homeFor } from '../../services/homeRoutes.js'
import './ClinicalLayout.css'

export default function ClinicalLayout({ session, children, pageLabel, bioinformaticsCounts = {} }) {
  const patient = session.role === 'patient'
  const manager = session.role === 'medical_manager'
  const bioinformatician = session.role === 'bioinformatician'
  const superAdmin = session.role === 'super_admin'
  const labAdmin = session.role === 'lab_administrator'
  const transporter = TRANSPORT_ROLES.includes(session.role)
  const physician = session.role === 'treating_physician'
  const roleLabel = patient ? 'Paciente' : manager ? 'Gerente médico' : bioinformatician ? 'Bioinformático' : superAdmin ? 'Super Admin' : labAdmin ? 'Administrativo' : transporter ? 'Transportista' : 'Médico tratante'
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const bioSection = searchParams.get('section') || 'inicio'
  const patientsArea = location.pathname.startsWith('/medico/pacientes')
  const chatArea = location.pathname.startsWith('/paciente/consultas')
  const studiesArea = location.pathname.startsWith('/estudios')
  const couponsArea = location.pathname.startsWith('/cupones')
  const simulatorArea = location.pathname === '/administrativo/simulador-bot'
  const studyStatusesArea = location.pathname === '/administrativo/estados-estudios'
  const transportArea = location.pathname.startsWith('/transporte')
  const routesArea = location.pathname === '/administrativo/ordenes-del-dia'
  const sampleSetsArea = location.pathname.startsWith('/administrativo/lotes')
  const logisticsView = transportArea ? ['Recorrido del día', '/transporte'] : routesArea ? ['Órdenes del día', '/administrativo/ordenes-del-dia']
    : sampleSetsArea ? ['Lotes', '/administrativo/lotes'] : null
  const simulatorEnabled = useSimulatorEnabled(labAdmin, session.access_token)
  const myAppointmentsArea = location.pathname === '/paciente/turnos' || location.pathname.startsWith('/paciente/estudios/')
  const myPhysiciansArea = location.pathname === '/paciente/medicos'
  const bioSectionLabels = {
    inicio: 'Inicio / Dashboard',
    disponibles: 'Estudios disponibles',
    analisis: 'En análisis',
    historial: 'Historial',
  }
  const viewLabel = logisticsView ? logisticsView[0] : studyStatusesArea ? 'Estados de Estudios' : simulatorArea ? 'Simular aviso del bot' : studiesArea ? (patient ? 'Mis estudios' : 'Solicitudes de estudio') : couponsArea ? (patient ? 'Mis cupones' : 'Cupones') : superAdmin ? 'Administración de usuarios' : patient ? (chatArea ? 'Consultas' : myAppointmentsArea ? 'Mis turnos' : myPhysiciansArea ? 'Mis médicos' : 'Reservar turno') : bioinformatician ? bioSectionLabels[bioSection] || bioSectionLabels.inicio : patientsArea ? 'Pacientes' : manager ? 'Catálogo de patologías' : 'Validación clínica'
  const home = homeFor(session.role)
  const viewPath = logisticsView ? logisticsView[1] : studyStatusesArea ? '/administrativo/estados-estudios' : simulatorArea ? '/administrativo/simulador-bot' : studiesArea ? '/estudios' : couponsArea ? '/cupones' : superAdmin
    ? home
    : patient
      ? (chatArea ? '/paciente/consultas' : myAppointmentsArea ? '/paciente/turnos' : myPhysiciansArea ? '/paciente/medicos' : home)
      : bioinformatician
        ? `${home}?section=${bioSection}`
        : patientsArea
          ? '/medico/pacientes'
          : '/catalogo/patologias'

  return <div className="clinical-shell">
    <a className="clinical-skip-link" href="#clinical-content">Ir al contenido</a>
    <aside className="clinical-sidebar" aria-label="Área clínica">
      <Link to={home} className="clinical-brand" aria-label="Exoma Care, inicio clínico">
        <span className="clinical-brand-icon"><Dna size={28} aria-hidden="true" /></span>
        <span><strong>Exoma <span>Care</span></strong><small>MEDICINA DE PRECISIÓN</small></span>
      </Link>
      <div className="clinical-role"><span>Rol activo</span><strong><i aria-hidden="true" />{roleLabel}</strong></div>
      <nav className="clinical-navigation" aria-label="Navegación clínica">
        <p>{superAdmin ? 'ADMINISTRACIÓN' : patient ? 'PORTAL DEL PACIENTE' : bioinformatician ? 'ANÁLISIS GENÓMICO' : manager ? 'GESTIÓN MÉDICA' : labAdmin ? 'GESTIÓN ADMINISTRATIVA' : transporter ? 'LOGÍSTICA' : 'CONSULTA CLÍNICA'}</p>
        {superAdmin && <NavLink to={home} className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <UserCog size={19} aria-hidden="true" /><span><strong>Usuarios y roles</strong><small>Altas de personal</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {(patient || labAdmin || superAdmin) && <NavLink to="/estudios" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <FileText size={19} aria-hidden="true" /><span><strong>{patient ? 'Mis estudios' : 'Solicitudes de estudio'}</strong><small>{patient ? 'Presupuesto y pagos' : 'Presupuestos y coberturas'}</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {labAdmin && simulatorEnabled && <NavLink to="/administrativo/simulador-bot" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <FlaskConical size={19} aria-hidden="true" /><span><strong>Simular aviso del bot</strong><small>SIMULACIÓN para demo</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {labAdmin && <NavLink to="/administrativo/estados-estudios" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <ClipboardList size={19} aria-hidden="true" /><span><strong>Estados de Estudios</strong><small>Cambio manual de estado</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {labAdmin && <NavLink to="/administrativo/ordenes-del-dia" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <RouteIcon size={19} aria-hidden="true" /><span><strong>Órdenes del día</strong><small>Recorridos por provincia</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {labAdmin && <NavLink to="/administrativo/lotes" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <Package size={19} aria-hidden="true" /><span><strong>Lotes</strong><small>Armado y envío</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {transporter && <NavLink to="/transporte" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <Truck size={19} aria-hidden="true" /><span><strong>Recorrido del día</strong><small>Retiros y llegada</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {patient && <NavLink to="/paciente/consultas" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <MessageCircle size={19} aria-hidden="true" /><span><strong>Consultas</strong><small>Estudios genéticos y patologías</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {patient && <NavLink to="/paciente/turnos" end className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <CalendarCheck size={19} aria-hidden="true" /><span><strong>Mis turnos</strong><small>Turnos reservados</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {patient && <NavLink to="/paciente/turnos/reservar" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <CalendarClock size={19} aria-hidden="true" /><span><strong>Reservar turno</strong><small>Centro, fecha y horario</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {patient && <NavLink to="/paciente/medicos" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <Stethoscope size={19} aria-hidden="true" /><span><strong>Mis médicos</strong><small>Acceso a tu historia clínica</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {bioinformatician && <>
          {[
            ['inicio', 'Inicio / Dashboard', LayoutDashboard, bioinformaticsCounts.total],
            ['disponibles', 'Estudios disponibles', Archive, bioinformaticsCounts.available],
            ['analisis', 'En análisis', ClipboardList, bioinformaticsCounts.analyzing],
            ['historial', 'Historial', History, bioinformaticsCounts.history],
          ].map(([section, label, Icon, count]) => (
            <Link
              key={section}
              to={`/bioinformatica/dashboard?section=${section}`}
              className={bioSection === section ? 'clinical-nav-active' : 'clinical-nav-link'}
              aria-current={bioSection === section ? 'page' : undefined}
            >
              <Icon size={19} aria-hidden="true" />
              <span><strong>{label}</strong></span>
              {Number.isInteger(count) && <small className="clinical-nav-count">{count}</small>}
            </Link>
          ))}
        </>}
        {physician && <NavLink to="/estudios" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <FileText size={19} aria-hidden="true" /><span><strong>Solicitudes de estudio</strong><small>Pedidos y presupuestos</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {(manager || superAdmin) && <NavLink to="/indicadores" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <BarChart3 size={19} aria-hidden="true" /><span><strong>Indicadores</strong><small>Reportes de gestión</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {(physician || manager || patient || superAdmin) && <NavLink to="/cupones" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <Ticket size={19} aria-hidden="true" /><span><strong>{patient ? 'Mis cupones' : 'Cupones'}</strong><small>Descuentos en estudios</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {physician && <NavLink to="/medico/pacientes" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          <Users size={19} aria-hidden="true" /><span><strong>Pacientes</strong><small>Gestión clínica y altas</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
        {(physician || manager) && <NavLink to="/catalogo/patologias" className={({ isActive }) => isActive ? 'clinical-nav-active' : 'clinical-nav-link'}>
          {manager ? <BookOpen size={19} aria-hidden="true" /> : <Stethoscope size={19} aria-hidden="true" />}
          <span><strong>{manager ? 'Catálogo de patologías' : 'Validación clínica'}</strong><small>Patologías y criterios</small></span><ChevronRight size={15} aria-hidden="true" />
        </NavLink>}
      </nav>
      <div className="clinical-sidebar-footer">
        <div className="clinical-profile">        <span className="clinical-avatar" aria-hidden="true">{patient ? 'PA' : manager ? 'GM' : bioinformatician ? 'BI' : superAdmin ? 'SA' : labAdmin ? 'AD' : transporter ? 'TR' : 'MT'}</span>
        <span><strong>{roleLabel}</strong><small>{patient ? 'Portal del paciente' : manager ? 'Administración del catálogo' : bioinformatician ? 'Análisis genómico' : superAdmin ? 'Gestión de usuarios' : labAdmin ? 'Gestión administrativa' : transporter ? 'Recorrido del día' : 'Gestión clínica'}</small></span>
        </div>
        <p><ShieldCheck size={14} aria-hidden="true" />Acceso según tu perfil</p>
      </div>
    </aside>
    <div className="clinical-workspace">
      <header className="clinical-topbar">
        <nav aria-label="Ubicación actual" className="clinical-breadcrumb"><span>Exoma Care</span><ChevronRight size={14} aria-hidden="true" /><Link to={viewPath}>{viewLabel}</Link>{pageLabel && pageLabel !== viewLabel && <><ChevronRight size={14} aria-hidden="true" /><strong>{pageLabel}</strong></>}</nav>
        <button type="button" className="clinical-logout" onClick={() => setSession(null)}><LogOut size={15} aria-hidden="true" /><span>Cerrar sesión</span></button>
      </header>
      <main id="clinical-content" className="clinical-main" tabIndex={-1}>{children}</main>
    </div>
  </div>
}
