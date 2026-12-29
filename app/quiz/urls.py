from django.urls import path
from . import teacher_views as teacher, views

urlpatterns = [
    # 인증
    path('auth/csrf', views.CSRFTokenView.as_view()),
    path('auth/register', views.RegisterView.as_view()),
    path('auth/login',    views.LoginView.as_view()),
    path('auth/logout',   views.LogoutView.as_view()),
    path('auth/me',       views.MeView.as_view()),

    # 퀴즈 세션
    path('quiz/sessions', views.QuizSessionCreateView.as_view()),
    path('quiz/sessions/<int:session_id>/problems', views.QuizSessionProblemsView.as_view()),
    path('quiz/sessions/<int:session_id>/submit',   views.QuizSessionSubmitView.as_view()),
    path('quiz/sessions/<int:session_id>/wrong-answers', views.QuizSessionWrongAnswersView.as_view()),
    path('quiz/sessions/<int:session_id>/recommendations', views.QuizSessionRecommendationsView.as_view()),
    path('quiz/sessions/<int:session_id>/chat',            views.QuizSessionChatView.as_view()),
    path('quiz/sessions/<int:session_id>/draft',           views.DraftAnswerView.as_view()),
    path('users/me/wrong-notes', views.WrongNoteView.as_view()),
    path('users/me/homework',    views.MyHomeworkView.as_view()),
    path('users/me/push',        views.PushView.as_view()),

    # 선생님
    path('teacher/students',                           teacher.StudentListView.as_view()),
    path('teacher/students/<int:student_id>',          teacher.StudentDetailView.as_view()),
    path('teacher/students/<int:student_id>/candidates', teacher.CandidateView.as_view()),
    path('teacher/students/<int:student_id>/preview',  teacher.PreviewView.as_view()),
    path('teacher/results/<int:result_id>',            teacher.MistakeTypeView.as_view()),
    path('teacher/students/<int:student_id>/homework', teacher.HomeworkCreateView.as_view()),
    path('teacher/students/<int:student_id>/goals',    teacher.GoalCreateView.as_view()),
    path('teacher/students/<int:student_id>/reports',  teacher.ReportCreateView.as_view()),
    path('teacher/homework/<int:homework_id>',         teacher.HomeworkDetailView.as_view()),
    path('teacher/goals/<int:goal_id>',                teacher.GoalDetailView.as_view()),
    path('teacher/reports/<int:report_id>',            teacher.ReportDetailView.as_view()),
]