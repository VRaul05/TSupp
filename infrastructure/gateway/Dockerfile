# Gateway · punto de entrada único (Nginx como reverse proxy)
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=6 CMD wget -qO- http://127.0.0.1/api/v1/health >/dev/null 2>&1 || exit 1
CMD ["nginx", "-g", "daemon off;"]
