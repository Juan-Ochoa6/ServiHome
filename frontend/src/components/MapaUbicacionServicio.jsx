import { useState } from 'react';
import L from 'leaflet';
import {
    MapContainer,
    Marker,
    TileLayer,
} from 'react-leaflet';
import 'leaflet/dist/leaflet.css';
import {
    SiGooglemaps,
    SiWaze,
} from '@icons-pack/react-simple-icons';

// Marcador con los colores de ServiHome.
const marcador = L.divIcon({
    className: 'marcador-servihome',
    html: `
        <div style="
            background: #23865b;
            width: 22px;
            height: 22px;
            border: 3px solid white;
            border-radius: 50%;
            box-shadow: 0 1px 6px #333;
        "></div>
    `,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
});

export default function MapaUbicacionServicio({ solicitud }) {
    const [mostrarOpciones, setMostrarOpciones] = useState(false);
    const { latitud, longitud, direccion_servicio } = solicitud;

    // Evitamos convertir null en cero.
    const tieneCoordenadas =
        latitud !== null &&
        latitud !== undefined &&
        longitud !== null &&
        longitud !== undefined &&
        Number.isFinite(Number(latitud)) &&
        Number.isFinite(Number(longitud));

    const destino = tieneCoordenadas
        ? `${latitud},${longitud}`
        : direccion_servicio;

    const urlGoogleMaps =
        `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(destino)}`;

    const urlWaze = tieneCoordenadas
        ? `https://waze.com/ul?ll=${latitud},${longitud}&navigate=yes`
        : `https://waze.com/ul?q=${encodeURIComponent(destino)}&navigate=yes`;

    return (
        <section className="ubicacion-solicitud">
            <h4>Ubicación del servicio</h4>

            {tieneCoordenadas ? (
                <>
                    <MapContainer
                        center={[Number(latitud), Number(longitud)]}
                        zoom={16}
                        scrollWheelZoom={false}
                        dragging={false}
                        doubleClickZoom={false}
                        style={{
                            height: '240px',
                            width: '100%',
                            borderRadius: '12px',
                        }}
                    >
                        <TileLayer
                            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                        />

                        <Marker
                            position={[
                                Number(latitud),
                                Number(longitud),
                            ]}
                            icon={marcador}
                        />
                    </MapContainer>

                    <p className="ubicacion-coordenadas">
                        El cliente compartió un punto exacto en el mapa.
                    </p>
                </>
            ) : (
                <p className="ubicacion-sin-coordenadas">
                    El cliente no seleccionó un punto exacto en el mapa.
                    Puedes utilizar la dirección registrada para orientarte:
                    <strong> {direccion_servicio}</strong>
                </p>
            )}


            <div className="acciones-navegacion">
                <button
                    type="button"
                    className="boton-como-llegar"
                    onClick={() => setMostrarOpciones(!mostrarOpciones)}
                    aria-expanded={mostrarOpciones}
                >
                    <span>📍 Cómo llegar</span>
                    <span>{mostrarOpciones ? '▲' : '▼'}</span>
                </button>

                {mostrarOpciones && (
                    <div className="opciones-navegacion">
                        <a
                            href={urlGoogleMaps}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="opcion-navegacion"
                        >
                            <SiGooglemaps
                                size={24}
                                color="#4285F4"
                                title="Google Maps"
                            />
                            Google Maps
                        </a>

                        <a
                            href={urlWaze}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="opcion-navegacion"
                        >
                            <SiWaze
                                size={24}
                                color="#33CCFF"
                                title="Waze"
                            />
                            Waze
                        </a>
                    </div>
                )}
            </div>

        </section>
    );
}
