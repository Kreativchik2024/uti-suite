<section>
    <header>
        <h2 class="text-lg font-medium text-gray-900">
            {{ __('Данные профиля') }}
        </h2>

        <p class="mt-1 text-sm text-gray-600">
            {{ __('Имя и эл. почта вашего аккаунта.') }}
        </p>
    </header>


    <form method="post" action="{{ route('profile.update') }}" class="mt-6 space-y-6">
        @csrf
        @method('patch')

        <div>
            <x-input-label for="name" :value="__('Имя')" />
            <x-text-input id="name" name="name" type="text" class="mt-1 block w-full" :value="old('name', $user->name)" required autofocus autocomplete="name" />
            <x-input-error class="mt-2" :messages="$errors->get('name')" />
        </div>

        <div>
            <x-input-label for="email" :value="__('Эл. почта')" />
            <x-text-input id="email" name="email" type="email" class="mt-1 block w-full" :value="old('email', $user->email)" required autocomplete="username" />
            <x-input-error class="mt-2" :messages="$errors->get('email')" />

        </div>

        @if($user->isAdmin())
            <div>
                <input type="hidden" name="allow_duplicate_records" value="0">
                <label class="flex items-center gap-2">
                    <input type="checkbox" name="allow_duplicate_records" value="1"
                           @checked(old('allow_duplicate_records', $user->canCreateDuplicateRecords()))>
                    <span class="text-sm font-medium">Суперадмин — разрешить добавление дублей</span>
                </label>
                <p class="mt-1 text-sm text-gray-600">Можно сразу добавить одинаковые записи, в том числе с тем же номером борта или фюзеляжем ПГП.</p>
                <x-input-error class="mt-2" :messages="$errors->get('allow_duplicate_records')" />
            </div>
        @endif

        <div class="flex items-center gap-4">
            <x-primary-button>{{ __('Сохранить') }}</x-primary-button>

            @if (session('status') === 'profile-updated')
                <p
                    x-data="{ show: true }"
                    x-show="show"
                    x-transition
                    x-init="setTimeout(() => show = false, 2000)"
                    class="text-sm text-gray-600"
                >{{ __('Сохранено.') }}</p>
            @endif
        </div>
    </form>
</section>
