FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.30-alpine
# nginx fills in ${PAYMENT_ORIGINS} at start and leaves its own $variables alone.
ENV NGINX_ENVSUBST_FILTER=PAYMENT_ORIGINS PAYMENT_ORIGINS=https://*.razorpay.com
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
