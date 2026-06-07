'''
ENSURE THIS VSCODE EDITOR WAS OPENED VIA THE UBUNTU COMMAND PROMPT, NOT THE WINDOWS COMMAND PROMPT
1. Open command prompt and type 'wsl' to switch to ubuntu file path
2. Copy the file path of the project folder and replace [folder_path]
3. Go to the project folder and rename the starting files with 'start1', 'start2' etc
4. Press run
'''

import os
import PIL
from PIL import Image

folder_path = "/mnt/c/Users/Colin/Downloads/Q2'26 Updates/5 Room Resale - 412 Serangoon Central"
starting_file = 'start1.jpg'
title = os.path.basename(folder_path)
counter = 1

# Return the counter as a string for renaming the files in order 
def getCounterString(counter):
    return f'{title}-00{counter}' if counter < 10 else f'{title}-0{counter}'

# Rename all single number files (e.g. 1.jpg -> 01.jpg) so they are in order in file system
def renameSingleNumFiles(mainFolder): 
    for file in mainFolder:
            name = file.split('.')[0]
            if len(name) == 1:
                os.rename(f'{folder_path}/{file}', f'{folder_path}/0{name}.jpg') 

def reorderFiles(mainFolder):
    global counter
    list1 = mainFolder[0:mainFolder.index(starting_file)]
    list2 = mainFolder[mainFolder.index(starting_file):]

    for file in list2:
        os.rename(f'{folder_path}/{file}', f'{folder_path}/{getCounterString(counter)}.jpg')
        counter += 1

    for file in list1:
        os.rename(f'{folder_path}/{file}', f'{folder_path}/{getCounterString(counter)}.jpg')
        counter += 1

def compressLargeFiles(mainFolder):
    for file in mainFolder:
        size_in_kb = os.path.getsize(f'{folder_path}/{file}') / pow(2, 10) # size in bytes / 2^10
        if size_in_kb > 25000:
            img = Image.open(f'{folder_path}/{file}')
            img.save(f'{folder_path}/{file}', optimize=True, quality=90)

print('Running...')
renameSingleNumFiles(mainFolder=os.listdir(folder_path))
reorderFiles(mainFolder=os.listdir(folder_path))
compressLargeFiles(mainFolder=os.listdir(folder_path))
print('Done')