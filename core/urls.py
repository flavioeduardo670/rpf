from django.urls import path, reverse_lazy
from django.contrib.auth import views as auth_views
from . import views
from .forms import LoginComLimiteForm

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='core/login.html', authentication_form=LoginComLimiteForm), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('acessos/', views.gerenciar_acessos, name='gerenciar_acessos'),
    path('organizacao/trocar/', views.trocar_organizacao, name='trocar_organizacao'),
    path('organizacao/', views.minha_organizacao, name='minha_organizacao'),
    path('organizacao/pessoas/', views.pessoas_da_organizacao, name='pessoas_da_organizacao'),
    path('senha/', auth_views.PasswordChangeView.as_view(
        template_name='core/trocar_senha.html', success_url=reverse_lazy('senha_trocada'),
    ), name='trocar_senha'),
    path('senha/trocada/', auth_views.PasswordChangeDoneView.as_view(template_name='core/senha_trocada.html'), name='senha_trocada'),
    path('', views.home, name='home'),
    path('perfil/', views.perfil, name='perfil'),
    path('moradores/', views.moradores, name='moradores'),
    path('moradores/exportar/', views.exportar_moradores_csv, name='exportar_moradores_csv'),
    path('configuracoes/formularios/', views.configurar_formularios, name='configurar_formularios'),
    path('configuracoes/listas/', views.configurar_listas, name='configurar_listas'),
    path('configuracoes/casa/', views.configurar_listas, name='configurar_casa'),
    path('manifest.webmanifest', views.pwa_manifest, name='pwa_manifest'),
    path('sw.js', views.pwa_service_worker, name='pwa_service_worker'),
    path('rock/pix/webhook/', views.webhook_pix, name='webhook_pix'),
    path('financeiro/pix/webhook/', views.webhook_pix, name='webhook_pix_financeiro'),
    # Um endereço por cliente: o Mercado Pago avisa no da organização dona do pagamento.
    path('rock/pix/webhook/<slug:organizacao>/', views.webhook_pix, name='webhook_pix_organizacao_rock'),
    path('financeiro/pix/webhook/<slug:organizacao>/', views.webhook_pix, name='webhook_pix_organizacao'),
]
