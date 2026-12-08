"""
URL configuration for rpf project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.views.generic import RedirectView
from django.conf import settings
from django.conf.urls.static import static
from core.views.health import healthz

urlpatterns = [
    # Antes apontava para um upload em media/ (que não existe no deploy nem no S3).
    path('favicon.ico', RedirectView.as_view(url=f"{settings.STATIC_URL}core/brand/favicon.svg", permanent=True)),
    path('healthz', healthz, name='healthz'),
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
    path('reunioes/', include('modulos.reunioes.urls')),
    path('calendario/', include('modulos.calendario.urls')),
    path('os/', include('modulos.manutencao.urls')),
    path('melhoria/', include('modulos.melhoria.urls')),
    path('utilidades/', include('modulos.utilidades.urls')),
    path('demanda/', include('modulos.demanda.urls')),
    path('producao/', include('modulos.producao.urls')),
    path('financas/', include('modulos.financas.urls')),
    path('suprimentos/', include('modulos.suprimentos.urls')),
    path('rock/', include('modulos.rock.urls')),
    path('ingressos/', include('modulos.rock.urls_loja')),
    path('almoxarifado/', include('modulos.almoxarifado.urls')),
    path('compras/', include('modulos.compras.urls')),
    path('financeiro/', include('modulos.financeiro.urls')),
]

if settings.DEBUG and settings.MEDIA_STORAGE_BACKEND == 'local':
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
