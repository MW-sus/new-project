from django.shortcuts import render, redirect
from django.contrib.auth.forms import UserCreationForm
from django.contrib import messages
from .forms import UserRegisterForm

# Create your views here.
def signup(request):
    
    if request.method == 'POST':
        form = UserRegisterForm(request.POST)
        if form.is_valid():
            form.save()
            username = form.cleaned_data.get('username')
            messages.success(request, f'Account succesfully created for {username}!')
            return redirect('login')
        else:
            print(form.errors.as_data()) 
    else:
        form = UserRegisterForm()
        
        
    return render(request, 'autent/signup.html', {'form':form})