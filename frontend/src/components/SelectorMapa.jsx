
import { useEffect } from 'react';
import {
    MapContainer,
    TileLayer,
    Marker,
    useMap,
    useMapEvents,
} from 'react-leaflet';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

// Centro geográfico aproximado de Colombia.
const CENTRO_COLOMBIA = [4.5709, -74.2973];

// Marcador personalizado con los colores de ServiHome.
const marcador = L.divIcon({
    className: 'marcador-servihome',
    html: '<div style="background:#23865b;width:22px;height:22px;border:3px solid white;border-radius:50%;box-shadow:0 1px 6px #333"></div>',
    iconSize: [28, 28],
    iconAnchor: [14, 14],
});

// Actualiza la vista cuando cambian las coordenadas.
function SincronizarVista({ posicion }) {
    const mapa = useMap();

    const latitud = posicion?.lat;
    const longitud = posicion?.lng;

    useEffect(() => {
        if (latitud != null && longitud != null) {
            mapa.panTo([latitud, longitud]);
        }
    }, [mapa, latitud, longitud]);

    return null;
}

// Permite seleccionar una ubicación haciendo clic
// o arrastrando el marcador.
function SelectorClic({ posicion, onSeleccionar }) {
    useMapEvents({
        click(evento) {
            onSeleccionar({
                lat: Number(evento.latlng.lat.toFixed(7)),
                lng: Number(evento.latlng.lng.toFixed(7)),
            });
        },
    });

    function actualizarPosicion(evento) {
        const punto = evento.target.getLatLng();

        onSeleccionar({
            lat: Number(punto.lat.toFixed(7)),
            lng: Number(punto.lng.toFixed(7)),
        });
    }

    return posicion ? (
        <Marker
            position={[posicion.lat, posicion.lng]}
            icon={marcador}
            draggable
            eventHandlers={{
                dragend: actualizarPosicion,
            }}
        />
    ) : null;
}

// Componente principal del selector de ubicación.
export default function SelectorMapa({ posicion, onSeleccionar }) {
    return (
        <div className="selector-mapa">
            <p>
                Haz clic en el mapa para señalar dónde se realizará el servicio.
                También puedes arrastrar el marcador para ajustar la ubicación.
            </p>

            <MapContainer
                center={CENTRO_COLOMBIA}
                zoom={6}
                scrollWheelZoom
                style={{
                    height: '350px',
                    width: '100%',
                    borderRadius: '12px',
                }}
            >
                <TileLayer
                    attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                />

                <SincronizarVista posicion={posicion} />

                <SelectorClic
                    posicion={posicion}
                    onSeleccionar={onSeleccionar}
                />
            </MapContainer>

            {posicion ? (
                <p className="coordenadas-mapa">
                    Ubicación seleccionada: {posicion.lat}, {posicion.lng}
                </p>
            ) : (
                <p className="coordenadas-mapa">
                    Aún no has seleccionado un punto.
                </p>
            )}
        </div>
    );
}
