FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src
COPY global.json Directory.Build.props Fifa.slnx ./
COPY Fifa.Web/Fifa.Web.csproj Fifa.Web/
COPY Fifa.Tests/Fifa.Tests.csproj Fifa.Tests/
RUN dotnet restore Fifa.slnx
COPY . .
RUN dotnet build Fifa.slnx -c Release --no-restore

FROM build AS publish
RUN dotnet publish Fifa.Web -c Release --no-build -o /app

FROM mcr.microsoft.com/dotnet/aspnet:10.0 AS final
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=publish /app .
ENV DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=false \
    ASPNETCORE_HTTP_PORTS=8080
USER $APP_UID
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=6 CMD curl -fsS http://127.0.0.1:8080/health || exit 1
ENTRYPOINT ["dotnet", "Fifa.Web.dll"]
