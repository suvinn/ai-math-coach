from django.urls import path
from . import views

urlpatterns = [
    # 인증
    path('auth/csrf', views.CSRFTokenView.as_view()),
    path('auth/register', views.RegisterView.as_view()),
    path('auth/login',    views.LoginView.as_view()),
    path('auth/logout',   views.LogoutView.as_view()),
    path('auth/me',       views.MeView.as_view()),

    # 단원별 문제 수와 푼 문제 수
    path('units', views.UnitListView.as_view()),

    # 퀴즈 세션
    path('quiz/sessions', views.QuizSessionCreateView.as_view()),
    path('quiz/sessions/<int:session_id>/problems', views.QuizSessionProblemsView.as_view()),
    path('quiz/sessions/<int:session_id>/submit',   views.QuizSessionSubmitView.as_view()),
    path('quiz/sessions/<int:session_id>/wrong-answers', views.QuizSessionWrongAnswersView.as_view()),
    path('quiz/sessions/<int:session_id>/recommendations', views.QuizSessionRecommendationsView.as_view()),
    path('quiz/sessions/<int:session_id>/chat',            views.QuizSessionChatView.as_view()),
    path('users/me/wrong-notes', views.WrongNoteView.as_view()),
]