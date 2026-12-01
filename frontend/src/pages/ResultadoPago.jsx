
import { Link, useSearchParams } from 'react-router-dom';
import { useCargar } from '../hooks/useCargar.js';
import { listarMisPagos } from '../services/catalogo.js';
import { ETIQUETAS_PAGO, CLASE_ESTADO_PAGO } from '../utils/etiquetas.js';
import { formatearPrecio } from '../utils/formato.js';
import Mensaje from '../components/Mensaje.jsx';

function ResultadoPago() {
    const [parametros] = useSearchParams();
    const pagoId = parametros.get('pago_id');

    const {
        datos: pagos,
        error,
        cargando,
        recargar,
    } = useCargar(listarMisPagos);

    const pago = pagos?.find(
        (item) => String(item.id) === pagoId
    );

    if (!pagoId || !/^\d+$/.test(pagoId)) {
        return (
            <section className="seccion">
                <div className="encabezado-seccion">
                    <span className="etiqueta">PAGO</span>
                    <h2>No se pudo identificar el pago</h2>
                    <p>La dirección no contiene un identificador válido.</p>
                </div>
                <Link className="boton-contactar" to="/solicitudes">
                    Volver a mis solicitudes
                </Link>
            </section>
        );
    }

    return (
        <section className="seccion">
            <div className="encabezado-seccion">
                <span className="etiqueta">MERCADO PAGO</span>
                <h2>Resultado del pago</h2>
                <p>Estamos verificando la información registrada por ServiHome.</p>
            </div>

            {cargando && <Mensaje tipo="info">Consultando el estado del pago...</Mensaje>}

            {!cargando && error && (
                <>
                    <Mensaje tipo="error">{error}</Mensaje>
                    <button type="button" className="boton-secundario" onClick={recargar}>
                        Volver a consultar
                    </button>
                </>
            )}

            {!cargando && !error && !pago && (
                <>
                    <Mensaje tipo="info">
                        Todavía no encontramos este pago. Es posible que el servidor esté
                        procesando la información.
                    </Mensaje>

                    <button
                        type="button"
                        className="boton-secundario"
                        onClick={recargar}
                    >
                        Consultar nuevamente
                    </button>
                </>
            )}

            {!cargando && !error && pago && (
                <div className="subbloque">
                    <div className="tarjeta-panel-cabecera">
                        <h3>Pago #{pago.id}</h3>
                        <span className={`estado-solicitud ${CLASE_ESTADO_PAGO[pago.estado] ?? ''}`}>
                            {ETIQUETAS_PAGO[pago.estado] ?? pago.estado}
                        </span>
                    </div>

                    <dl className="datos-panel">
                        <dt>Valor</dt>
                        <dd>{formatearPrecio(pago.monto_total)}</dd>

                        <dt>Método</dt>
                        <dd>Mercado Pago</dd>
                    </dl>

                    {pago.estado === 'pagado' && (
                        <Mensaje tipo="exito">
                            ¡El pago fue confirmado por ServiHome!
                        </Mensaje>
                    )}

                    {pago.estado === 'pendiente' && (
                        <>
                            <Mensaje tipo="info">
                                Tu pago todavía está pendiente de confirmación. Esta página no
                                significa que el pago haya sido aprobado.
                            </Mensaje>
                            <button
                                type="button"
                                className="boton-secundario"
                                onClick={recargar}
                            >
                                Consultar nuevamente
                            </button>
                        </>
                    )}

                    {pago.estado === 'fallido' && (
                        <Mensaje tipo="error">
                            El pago no pudo ser confirmado.
                        </Mensaje>
                    )}

                    {pago.estado === 'reembolsado' && (
                        <Mensaje tipo="info">
                            Este pago fue reembolsado.
                        </Mensaje>
                    )}
                </div>
            )}

            <div className="solicitud-acciones">
                <Link className="boton-contactar" to="/solicitudes">
                    Volver a mis solicitudes
                </Link>
            </div>
        </section>
    );
}

export default ResultadoPago;
