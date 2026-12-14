import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { EJE, altoPorFilas } from '../formato.js'
import { COLOR, COLOR_2, leyenda, mesCorto } from '../formatoEstudios.jsx'

// Barras acostadas de los paneles de estudios y pagos: una categoría por fila, la mayor arriba.
// series: [[campo, nombre, color?]]; con dos o más se apilan (con 2 px de separación) y llevan leyenda.
export function BarrasAcostadas({ datos, categoria, series, formato = (v) => v, ejeFormato, ancho = 170, dominio }) {
  const apiladas = series.length > 1
  return <ResponsiveContainer width="100%" height={altoPorFilas(datos ?? [])}>
    <BarChart data={datos} layout="vertical" margin={{ left: 10, right: 16 }}>
      <CartesianGrid strokeDasharray="3 3" horizontal={false} />
      <XAxis tick={EJE} type="number" tickFormatter={ejeFormato ?? formato} domain={dominio} allowDecimals={false} />
      <YAxis tick={EJE} type="category" dataKey={categoria} width={ancho} interval={0} />
      <Tooltip formatter={(valor, nombre) => [formato(valor), nombre]} />
      {apiladas && <Legend formatter={leyenda} />}
      {series.map(([campo, nombre, color], i) => <Bar key={campo} dataKey={campo} name={nombre}
        stackId={apiladas ? 'a' : undefined} fill={color ?? (i ? COLOR_2 : COLOR)} stroke="#fff" strokeWidth={apiladas ? 2 : 0}
        radius={!apiladas || i === series.length - 1 ? [0, 4, 4, 0] : 0} />)}
    </BarChart>
  </ResponsiveContainer>
}

// Columnas por mes o por categoría corta.
export function Columnas({ datos, categoria, series, formato = (v) => v, ejeFormato }) {
  const apiladas = series.length > 1
  return <ResponsiveContainer width="100%" height={260}>
    <BarChart data={datos} margin={{ left: 10, right: 16 }}>
      <CartesianGrid strokeDasharray="3 3" vertical={false} />
      <XAxis tick={EJE} dataKey={categoria} interval={0} tickFormatter={mesCorto} />
      <YAxis tick={EJE} tickFormatter={ejeFormato ?? formato} width={80} allowDecimals={false} />
      <Tooltip formatter={(valor, nombre) => [formato(valor), nombre]} />
      {apiladas && <Legend formatter={leyenda} />}
      {series.map(([campo, nombre, color], i) => <Bar key={campo} dataKey={campo} name={nombre}
        stackId={apiladas ? 'a' : undefined} fill={color ?? (i ? COLOR_2 : COLOR)} stroke="#fff" strokeWidth={apiladas ? 2 : 0}
        radius={!apiladas || i === series.length - 1 ? [4, 4, 0, 0] : 0} />)}
    </BarChart>
  </ResponsiveContainer>
}
