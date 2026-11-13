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
If the test's key signature contains only sharps the flat row is hidden, and if it contains only flats the sharp row is hidden, since the key's notes cannot be spelled with the other accidental.

As soon as the display shows the stave a timer is started that times how long it took the user to enter the result.  Once a note has been selected the system will show if the answer was correct and wait for 1 second before showing the next question/stave.

This repeates until the number of questions has been shown.  Then the quiz is complete and we show all the questions with the correct answer beside it a note of how long it took to be answered and a tick or cross to indicate that the user got it write or wrong.

There is are buttons available to allow the user to return to start or to review historical results.  

## Table of scales used for each grade.
| Grade | New major scales | New minor scales |
|---|---|---|
| 1 | C, G, F | A, D |
| 2 | D, A | E, G |
| 3 | B♭, E♭ | B, C |
| 4 | B, F♯, A♭ | F♯, F |
| 5 | E, D♭ | C♯, G♯, E♭, B♭ |
| 6 | none | none |
| 7 | none | none |
| 8 | none | none |

When running a test where the user will be shown some sharps please use the key signature of one of the scales that include sharps to define the notes that are sharpened.  The key signature can be selected at random but should remain consistent throught the test.  The key signature can be selected from the selected grade level of the user and can  use any scale from that grade or the lower ones.  eg. If the user is grade 3 then use the scales from grade 1, 2 & 3 to select the key signature.

The same process for flats but obviously use the scales that include flat notes rather than sharps.

If the user has selected both flats and sharps then show either key signature.

This means there is no need to display a sharp or flat on the notes themselves as they are shown up.




## Settings
|Setting description | Setting Default | Setting Min value or options | Setting max value|
|--------------------|-----------------|-------------------|------------------|
|Number of Questions | 10              | 3                 | 20               |
|Scope               |Bass+treble.     | Bass - GtoC, Treble- C to F, GreatOctave, Small Octave, One-lined Octave, Two Lined Octave, all - 4 octaves|
| Include sharps     | false |
| Include flats      | false |
| Questions time out | 300 | 180 | 1000|
| History Retention | 30 | 1 | 90 |
| Grade level | 5 | 1 (Grade 1 to Grade 8) | 8 |
| Mode | System default | System default, Light, Dark |

The Mode setting controls whether the app is displayed with a light or dark colour scheme; "System default" follows the operating system's preference. It is a per-device display preference, so it is stored in the browser rather than in the user's workflow.




# Backend processing
The backend of this application is based on Temporal workflows.  When a user initially "logs on" the app will send an update with start to start the workflow, using their name as the unique workflow id.  If the workflow already exists then this will return the settings they have selected.  If it is a new workflow then the settings are set using the defaults and these are returned.
When the user selectes to play the game the workflow will return a series of notes to select, the number being determined by the number of questions.  As the user answers questions the app will send a message to provide the success or fail result and the time it took from the display of the image with the notes to the time the user selected the note to show.  Once the final question is responded to the workflow will calculate the accuracy of the user in this test and the average time it took to complete the questions.  If the user does not respond to a question in 5 minutes (Configurable) then the workflow will automatically set that test as complete, calculate the accuracy and average time for the questions that were answered.  If only 1 question was answered then throw away the results for this test.

At any point the user can request to see the historical results, when this query comes in return the summarised data showing the test date/time, accuracy and average time for all the tests that are on record.

If the user does not interact with the workflow for the duration of he history retention then the workflow can be closed.  Every time the user interacts with the workflow for the running of a test this timer is reset to continue.  This means a users workflow can last for many months/years and so the continue as new feature will have to be available.  When the workflow is suggested to continue-as-new then summarise the tests, initially on a daily basis and if the data/result set is approaching 2Mb then summarise it to weekly averages.  Ensure the settings are copied into the new workflow on continue-as-new.


ß