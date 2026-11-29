
import { Link } from 'react-router-dom';

function PoliticaCookies() {
  return (
    <section className="pagina-legal">
      <div className="legal-contenido">
        <span className="legal-etiqueta">SERVIHOME</span>

        <h1>Política de cookies y tecnologías similares</h1>

        <p className="legal-actualizacion">
          Última actualización: noviembre de 2026
        </p>

        <p>
          En ServiHome nos importa la privacidad de nuestros usuarios.
          Por eso, explicamos qué tecnologías de almacenamiento utiliza
          la plataforma, qué información se registra y cómo puedes
          administrar tus preferencias.
        </p>

        <h2>1. ¿Qué son las cookies y las tecnologías similares?</h2>
        <p>
          Las cookies son pequeños archivos de información que los
          sitios web pueden almacenar en el navegador de un usuario.
          Existen también otras tecnologías, como el almacenamiento
          local del navegador (localStorage), que permiten conservar
          información en el dispositivo para recordar determinadas
          preferencias.
        </p>

        <h2>2. ¿Qué tecnologías utiliza ServiHome?</h2>
        <p>
          Actualmente, ServiHome utiliza principalmente localStorage
          para recordar las preferencias de consentimiento y un
          identificador único del visitante.
        </p>

        <p>
          Las preferencias se conservan en el navegador para evitar
          que el aviso de consentimiento aparezca nuevamente en cada
          visita. Además, cuando se registra una elección, esta se
          envía al servidor de ServiHome para conservar un registro
          del consentimiento.
        </p>

        <p>
          El identificador del visitante permite relacionar los
          registros de preferencias con un mismo navegador. Cuando
          el usuario tiene una sesión iniciada, el registro también
          puede asociarse a su cuenta. Este identificador no constituye
          por sí mismo una identificación personal ni una prueba de
          identidad.
        </p>

        <p>
          El registro almacenado en el servidor incluye las preferencias
          seleccionadas, la fecha del consentimiento y la versión de
          la política aplicable.
        </p>

        <h2>3. Tipos de preferencias</h2>

        <h3>Cookies y tecnologías necesarias</h3>
        <p>
          Son las tecnologías indispensables para conservar las
          preferencias de consentimiento y permitir el funcionamiento
          de las funcionalidades relacionadas con ellas. Estas
          opciones permanecen activas y no pueden deshabilitarse
          desde el panel de preferencias.
        </p>

        <h3>Cookies y tecnologías analíticas</h3>
        <p>
          Esta categoría está prevista para tecnologías que permitan
          comprender cómo interactúan los usuarios con la plataforma
          y contribuir a mejorar sus funcionalidades.
        </p>

        <p>
          Actualmente, ServiHome no tiene integrada una herramienta
          de analítica que se active mediante esta preferencia.
          Seleccionar la opción analítica únicamente registra la
          elección del usuario y no implica que se estén recopilando
          datos mediante una herramienta de analítica.
        </p>

        <h2>4. ¿Cómo puedes administrar tus preferencias?</h2>
        <p>
          Al ingresar a ServiHome puedes aceptar todas las opciones,
          rechazar las opcionales o configurar tus preferencias
          individualmente. Las tecnologías opcionales solo deberán
          utilizarse cuando exista la autorización correspondiente.
        </p>

        <p>
          Después de guardar tu elección, puedes volver a abrir el
          panel mediante el enlace «Preferencias de cookies» ubicado
          en el pie de página de la plataforma. Desde allí puedes
          modificar tus preferencias. Cada nueva elección se registra
          en el servidor.
        </p>

        <p>
          También puedes eliminar los datos almacenados desde la
          configuración de tu navegador. Si eliminas esos datos,
          ServiHome podría no reconocer las preferencias anteriores
          en ese navegador y mostrar nuevamente el aviso de
          consentimiento.
        </p>

        <h2>5. Conservación de la información</h2>
        <p>
          Las preferencias se conservan en el navegador hasta que
          el usuario elimine los datos almacenados o estos sean
          modificados. Los registros enviados al servidor se conservan
          conforme a los criterios de almacenamiento que defina
          ServiHome.
        </p>

        <p>
          El plazo específico de conservación de los registros en
          el servidor está pendiente de definición por parte del
          equipo responsable del proyecto.
        </p>

        <h2>6. Cambios en esta política</h2>
        <p>
          ServiHome podrá actualizar esta política cuando cambien
          las funcionalidades de la plataforma o las tecnologías
          utilizadas. Publicaremos aquí la versión actualizada y
          solicitaremos nuevamente las preferencias cuando corresponda.
        </p>

        <h2>7. Contacto</h2>
        <p>
          Si tienes preguntas sobre esta política o sobre el uso
          de tecnologías de almacenamiento en ServiHome, puedes
          comunicarte con el equipo responsable mediante los canales
          oficiales de contacto de la plataforma.
        </p>

        <div className="legal-volver">
          <Link to="/">Volver al inicio</Link>
        </div>
      </div>
    </section>
  );
}

export default PoliticaCookies;
