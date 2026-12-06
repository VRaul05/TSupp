import { useEffect, useState } from "react";
import { refreshUnread, unreadCount } from "../services/notificationService";

/** Número de notificaciones sin leer; se actualiza al marcarlas como leídas. */
export function useUnreadCount() {
  const [count, setCount] = useState(() => unreadCount());

  useEffect(() => {
    const update = () => setCount(unreadCount());
    window.addEventListener("notifications-changed", update);
    refreshUnread(); // trae los avisos del servicio tickets
    const timer = window.setInterval(refreshUnread, 60_000);
    return () => {
      window.removeEventListener("notifications-changed", update);
      window.clearInterval(timer);
    };
  }, []);

  return count;
}
