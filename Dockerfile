# Test image for building and running Sonarr from this checkout.
# Not the official Sonarr image (use linuxserver/sonarr or hotio/sonarr in
# production) — this exists so branch features can be tried locally in an
# isolated container. See TESTING.md.

FROM node:22 AS ui
WORKDIR /src
COPY package.json yarn.lock tsconfig.json vite.config.ts index.html ./
RUN yarn install --frozen-lockfile --network-timeout 600000
COPY frontend ./frontend
RUN yarn build

FROM mcr.microsoft.com/dotnet/sdk:10.0.405 AS backend
WORKDIR /src
COPY global.json ./
COPY .editorconfig ./
COPY Logo ./Logo
COPY src ./src
# Analyzers are disabled to speed up the test build; CI still runs them.
RUN dotnet build src/Sonarr.sln -c Release -p:EnableAnalyzers=false

FROM mcr.microsoft.com/dotnet/aspnet:10.0
WORKDIR /app/sonarr
COPY --from=backend /src/_output/net10.0 ./
COPY --from=ui /src/_output/UI ./UI
EXPOSE 8989
VOLUME /config
ENTRYPOINT ["./Sonarr", "-nobrowser", "-data=/config"]
