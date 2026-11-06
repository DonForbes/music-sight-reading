# Specification of application

# Overview

This is an app specifically designed for a student of music.  It will allow the user to start a test, the test will show a number of pictures of the music stave.  The stave will show the base and treble clefs with a single crotchet note in it.  The user must select the note it represents and will be timed in doing so.    The user will be shown a number of differnt notes and once all notes identified the results will be shown, which they answered correctly and the time it took for each.

The results of each run are captured and then graphs can be created over time that show the accuracy (how many correc for each test) and performance (average time to answer the question). 

# Technical implementation instructions
The UI is to be made appropriate to show either on a mobile phone or a computer browser.  It is to be written using typescript and react.
The backend is to be a Temporal application and the data for each test will be captured in a workflow.  The backend worker application is to be written in python.
All Temporal related work is done via the worker.  It will provide a REST endpoint that the UI can call to start workflows, query existing, send signals etc.

# user experience
The first screen catchs the user name.  Once a name has been entered they can click login.  There is no authentication required but the system will automatically look see if the user has used the system in the last 40 days.  
Once logged in they see a title of the "user name - Sight Reading". At the far right hand of the top of the screen there is a settings icon that if the user clicks will bring up the abilty to set some settings.  The details of what can be changed and what the defaults are is descrived later.
This screen will have a single button to play the game.  In the future there may be more "game" options but initial release will just have one.
A second button will be available for an existing user the button will be called "Historical resutls summary". If clicked the user can see their performance over time.

## Game Screen
This screen is displayed if the user wants to play the game.  The settings will define how many questions will be in the quiz and how widely the notes may vary.  
The screen will show a graphic with both Base and Treble Clefs in for all scopes.  There will be one crotchet displayed on screen.  
Below the screen will be buttons with letters A, B, C, D, E, F, G
Just below these will be the same series of letters followed by a superscript sharp symbol if teh settings includes sharps
Just below these will be the same series of letters followed by a superscript flat symbol if the settings include flats

As soon as the display shows the stave a timer is started that times how long it took the user to enter the result.  Once a note has been selected the system will show if the answer was correct and wait for 1 second before showing the next question/stave.

This repeates until the number of questions has been shown.  Then the quiz is complete and we show all the questions with the correct answer beside it a note of how long it took to be answered and a tick or cross to indicate that the user got it write or wrong.

There is are buttons available to allow the user to return to start or to review historical results.  




## Settings
|Setting description | Setting Default | Setting Min value or options | Setting max value|
|--------------------|-----------------|-------------------|------------------|
|Number of Questions | 10              | 3                 | 20               |
|Scope               |Bass+treble.     | Bass - GtoC, Treble- C to F, GreatOctave, Small Octave, One-lined Octave, Two Lined Octave, all - 4 octaves|
| Include sharps     | false |
| Include flats      | false |



# Backend processing
